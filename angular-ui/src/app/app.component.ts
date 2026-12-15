import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';

interface Finding {
  finding_id: string;
  submission_clause: string;
  issue_type: string;
  severity: string;
  why_it_matters: string;
  evidence_broker: string;
  evidence_standard: string;
  comparison_source: string;
  red_line_ids: string[];
  prior_approval_refs: string[];
  recommended_action: string;
  confidence: number;
}

interface Submission {
  insured: string;
  broker_reference: string;
  inferred_lob: string;
  period: string;
}

interface Precedent {
  ref: string;
  lob: string;
  relevant: boolean;
  similarity: number;
  scope: string;
  note: string;
  caution: string;
}

interface FindingsReport {
  submission: Submission;
  findings: Finding[];
  precedents?: Precedent[];
}

type SubmissionDecision = 'accept' | 'refer' | 'decline';

interface AuditEvent {
  at: string;              // ISO timestamp
  action: string;          // finding_decision | note_saved | submission_decision | reset
  finding_id?: string;
  value?: string;
  note?: string;
}

interface ReviewState {
  decisions: Record<string, string | undefined>;
  notes: Record<string, string>;
  submissionDecision: SubmissionDecision | null;
  lastDecisionTime: string;
  audit: AuditEvent[];
}

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css',
})
export class AppComponent implements OnInit {
  data: FindingsReport | null = null;
  activeId: string | null = null;
  loadError = false;
  bannerOpen = true;

  decisions: Record<string, string | undefined> = {};
  notes: Record<string, string> = {};
  saveStatus: Record<string, string> = {};
  audit: AuditEvent[] = [];

  submissionDecision: SubmissionDecision | null = null;
  lastDecisionTime = '';

  constructor(private http: HttpClient) {}

  ngOnInit(): void {
    this.http.get<FindingsReport>('findings.json').subscribe({
      next: (d) => {
        this.data = d;
        this.activeId = d.findings[0]?.finding_id ?? null;
        this.restore();
      },
      error: () => (this.loadError = true),
    });
  }

  // ── Persistence (browser-local, per submission) ────────────────────────────

  private get storageKey(): string {
    return `uwc-review:${this.data?.submission.broker_reference ?? 'unknown'}`;
  }

  private persist(): void {
    const state: ReviewState = {
      decisions: this.decisions,
      notes: this.notes,
      submissionDecision: this.submissionDecision,
      lastDecisionTime: this.lastDecisionTime,
      audit: this.audit,
    };
    try {
      localStorage.setItem(this.storageKey, JSON.stringify(state));
    } catch {
      /* storage unavailable (private mode) — review still works for this session */
    }
  }

  private restore(): void {
    try {
      const raw = localStorage.getItem(this.storageKey);
      if (!raw) return;
      const s = JSON.parse(raw) as Partial<ReviewState>;
      this.decisions = s.decisions ?? {};
      this.notes = s.notes ?? {};
      this.submissionDecision = s.submissionDecision ?? null;
      this.lastDecisionTime = s.lastDecisionTime ?? '';
      this.audit = s.audit ?? [];
    } catch {
      /* corrupt or unavailable storage — start fresh */
    }
  }

  private log(event: Omit<AuditEvent, 'at'>): void {
    this.audit.push({ at: new Date().toISOString(), ...event });
    this.persist();
  }

  // ── Derived data ──────────────────────────────────────────────────────────

  get findings(): Finding[] {
    return this.data?.findings ?? [];
  }

  get precedents(): Precedent[] {
    return this.data?.precedents ?? [];
  }

  get active(): Finding | undefined {
    return this.findings.find((f) => f.finding_id === this.activeId);
  }

  get redLineCount(): number {
    return this.findings.filter((f) => f.severity === 'RED_LINE').length;
  }

  get materialCount(): number {
    return this.findings.filter((f) => f.severity === 'MATERIAL').length;
  }

  get reviewedCount(): number {
    return Object.values(this.decisions).filter(Boolean).length;
  }

  /** Is this precedent cited by the currently selected finding? */
  citedByActive(p: Precedent): boolean {
    return !!this.active?.prior_approval_refs.includes(p.ref);
  }

  sevLabel(sev: string): string {
    return sev === 'RED_LINE' ? 'RED LINE' : sev;
  }

  select(f: Finding): void {
    this.activeId = f.finding_id;
  }

  // ── Underwriter actions ───────────────────────────────────────────────────

  setDecision(f: Finding, act: string): void {
    const next = this.decisions[f.finding_id] === act ? undefined : act;
    this.decisions[f.finding_id] = next;
    this.log({ action: 'finding_decision', finding_id: f.finding_id, value: next ?? 'cleared' });
  }

  saveNote(f: Finding): void {
    this.log({ action: 'note_saved', finding_id: f.finding_id, note: this.notes[f.finding_id] ?? '' });
    this.saveStatus[f.finding_id] = '✓ Saved to audit log at ' + new Date().toLocaleTimeString();
  }

  decide(val: SubmissionDecision): void {
    if (val === 'accept' && this.redLineCount > 0) {
      const ok = confirm(
        `This submission has ${this.redLineCount} unresolved RED-LINE breach(es). ` +
          `Accepting with conditions overrides the system recommendation to decline/refer. Continue?`
      );
      if (!ok) return;
    }
    this.submissionDecision = val;
    this.lastDecisionTime = new Date().toLocaleTimeString();
    this.log({ action: 'submission_decision', value: val });
  }

  get decisionLabel(): string {
    switch (this.submissionDecision) {
      case 'accept': return 'ACCEPTED WITH CONDITIONS';
      case 'refer': return 'REFERRED TO COMMITTEE';
      case 'decline': return 'DECLINED';
      default: return '';
    }
  }

  /** Download the review — decisions, notes and every audit event — as JSON. */
  exportAudit(): void {
    if (!this.data) return;
    const payload = {
      exported_at: new Date().toISOString(),
      submission: this.data.submission,
      submission_decision: this.submissionDecision,
      findings: this.findings.map((f) => ({
        finding_id: f.finding_id,
        severity: f.severity,
        ai_confidence: f.confidence,
        underwriter_decision: this.decisions[f.finding_id] ?? null,
        underwriter_note: this.notes[f.finding_id] ?? '',
      })),
      audit_trail: this.audit,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `audit-${this.data.submission.broker_reference}.json`;
    a.click();
    URL.revokeObjectURL(url);
  }

  resetReview(): void {
    if (!confirm('Clear all decisions, notes and the audit trail for this submission?')) return;
    this.decisions = {};
    this.notes = {};
    this.saveStatus = {};
    this.submissionDecision = null;
    this.lastDecisionTime = '';
    this.audit = [];
    try {
      localStorage.removeItem(this.storageKey);
    } catch {
      /* ignore */
    }
  }

  // Highlight the evidence span inside the full clause text.
  highlightParts(full: string, snippet: string): { text: string; mark: boolean }[] {
    if (!full) return [{ text: '', mark: false }];
    const clean = (snippet || '').replace(/\s*\.\.\.\s*$/, '').trim();
    const idx = full.toLowerCase().indexOf(clean.toLowerCase().slice(0, 40));
    if (!clean || idx === -1) return [{ text: full, mark: false }];
    const end = Math.min(full.length, idx + clean.length);
    return [
      { text: full.slice(0, idx), mark: false },
      { text: full.slice(idx, end), mark: true },
      { text: full.slice(end), mark: false },
    ];
  }
}
