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
  evidence_verified?: boolean;
}

interface SourceDocument {
  name: string;
  role: string;
  method: string;
  pages?: number;
  ocr_pages?: number[];
  ocr_confidence?: number | null;
  items?: number;
}

interface Health {
  ok: boolean;
  llm_configured: boolean;
  model: string;
  ocr_available: boolean;
  supported_types: string[];
  max_upload_mb: number;
}

interface Job {
  job_id: string;
  status: 'queued' | 'running' | 'done' | 'error';
  stage: string;
  stage_label: string;
  progress: number;
  report?: FindingsReport;
  error?: string;
  source_documents?: SourceDocument[];
}

type UploadRole = 'broker' | 'standard' | 'red_lines' | 'priors' | 'schedule';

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
  source_documents?: SourceDocument[];
  run?: { model: string; clauses_reviewed: number; findings: number; unverified_evidence: number };
  replay?: { note: string };
}

type ReviewKind = 'sample' | 'replay' | 'upload';

const DEFAULT_TYPES = ['.bmp', '.csv', '.docx', '.jpeg', '.jpg', '.md', '.pdf', '.png', '.tif', '.tiff', '.txt', '.webp', '.xlsx'];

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

  // Local app (FastAPI backend) — absent on the static demo
  health: Health | null = null;
  view: 'review' | 'upload' = 'review';
  kind: ReviewKind = 'sample';
  replaying = false;
  uploads: Record<UploadRole, File[]> = { broker: [], standard: [], red_lines: [], priors: [], schedule: [] };
  job: Job | null = null;
  submitError = '';
  private pollTimer: ReturnType<typeof setTimeout> | null = null;

  decisions: Record<string, string | undefined> = {};
  notes: Record<string, string> = {};
  saveStatus: Record<string, string> = {};
  audit: AuditEvent[] = [];

  submissionDecision: SubmissionDecision | null = null;
  lastDecisionTime = '';

  constructor(private http: HttpClient) {}

  ngOnInit(): void {
    this.loadSample();
    this.http.get<Health>('api/health').subscribe({
      next: (h) => (this.health = h && h.ok ? h : null),
      error: () => (this.health = null),
    });
  }

  /** No API behind the page (the hosted static demo). */
  get demoMode(): boolean {
    return !this.health;
  }

  private show(report: FindingsReport, kind: ReviewKind): void {
    this.data = report;
    this.kind = kind;
    this.activeId = report.findings[0]?.finding_id ?? null;
    this.decisions = {};
    this.notes = {};
    this.saveStatus = {};
    this.submissionDecision = null;
    this.lastDecisionTime = '';
    this.audit = [];
    this.restore();
    this.view = 'review';
  }

  loadSample(): void {
    this.http.get<FindingsReport>('findings.json').subscribe({
      next: (d) => this.show(d, 'sample'),
      error: () => (this.loadError = true),
    });
  }

  // ── Upload & review (local app only) ───────────────────────────────────────

  get accept(): string {
    return (this.health?.supported_types ?? DEFAULT_TYPES).join(',');
  }

  get wordingAccept(): string {
    return (this.health?.supported_types ?? DEFAULT_TYPES).filter((t) => t !== '.xlsx' && t !== '.csv').join(',');
  }

  /**
   * Static demo: play back a recorded review of the scanned sample (broker wording
   * uploaded as an image-only PDF and OCR'd), stage by stage, as the local app would.
   */
  replaySample(): void {
    if (this.replaying) return;
    this.replaying = true;
    this.submitError = '';
    this.http.get<FindingsReport>('demo-review.json').subscribe({
      next: (report) => {
        const docs = report.source_documents ?? [];
        const steps: [string, string, number, number, boolean][] = [
          // stage, label, progress, ms before next step, show source chips
          ['upload', 'Uploading documents', 0.02, 700, false],
          ['parse', 'Reading documents (OCR for scanned pages)', 0.05, 2200, false],
          ['compare', 'Comparing clauses against the standard wording', 0.10, 2600, true],
          ['redlines', 'Checking red lines', 0.45, 1800, true],
          ['precedents', 'Assessing prior approvals', 0.65, 1800, true],
          ['assemble', 'Assembling findings', 0.95, 900, true],
        ];
        const run = (i: number) => {
          if (i >= steps.length) {
            this.replaying = false;
            this.job = null;
            this.show(report, 'replay');
            return;
          }
          const [stage, label, progress, wait, chips] = steps[i];
          this.job = { job_id: 'replay', status: 'running', stage, stage_label: label, progress,
            source_documents: chips ? docs : undefined };
          this.pollTimer = setTimeout(() => run(i + 1), wait);
        };
        run(0);
        this.scrollToJob();
      },
      error: () => {
        this.replaying = false;
        this.submitError = 'Could not load the recorded review.';
      },
    });
  }

  get canSubmit(): boolean {
    return !!this.uploads.broker.length && !!this.uploads.standard.length &&
      !!this.uploads.red_lines.length && !this.jobRunning;
  }

  get jobRunning(): boolean {
    return !!this.job && (this.job.status === 'queued' || this.job.status === 'running');
  }

  pick(role: UploadRole, ev: Event): void {
    const input = ev.target as HTMLInputElement;
    this.uploads[role] = Array.from(input.files ?? []);
  }

  fileNames(role: UploadRole): string {
    return this.uploads[role].map((f) => f.name).join(', ');
  }

  startReview(): void {
    if (!this.canSubmit) return;
    const form = new FormData();
    (Object.keys(this.uploads) as UploadRole[]).forEach((role) =>
      this.uploads[role].forEach((f) => form.append(role, f, f.name)));
    this.submitError = '';
    this.job = { job_id: '', status: 'queued', stage: 'upload', stage_label: 'Uploading documents', progress: 0.01 };
    this.http.post<{ job_id: string }>('api/reviews', form).subscribe({
      next: (r) => {
        this.scrollToJob();
        this.poll(r.job_id);
      },
      error: (e) => {
        this.job = null;
        this.submitError = e?.error?.detail ?? 'Upload failed — is the server running?';
      },
    });
  }

  private scrollToJob(): void {
    setTimeout(() => document.querySelector('.job')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 50);
  }

  private poll(jobId: string): void {
    this.http.get<Job>(`api/reviews/${jobId}`).subscribe({
      next: (j) => {
        this.job = j;
        if (j.status === 'done' && j.report) {
          this.show(j.report, 'upload');
          this.job = null;
        } else if (j.status === 'error') {
          this.submitError = j.error ?? 'The review failed.';
        } else {
          this.pollTimer = setTimeout(() => this.poll(jobId), 1500);
        }
      },
      error: () => {
        this.submitError = 'Lost contact with the server.';
        this.job = null;
      },
    });
  }

  cancelPolling(): void {
    if (this.pollTimer) clearTimeout(this.pollTimer);
    this.job = null;
    this.replaying = false;
  }

  methodLabel(d: SourceDocument): string {
    switch (d.method) {
      case 'ocr': return 'OCR';
      case 'pdf-mixed': return `PDF + OCR (p. ${(d.ocr_pages ?? []).join(', ')})`;
      case 'pdf-text': return 'PDF text';
      case 'docx': return 'DOCX';
      default: return d.method.toUpperCase();
    }
  }

  isOcr(d: SourceDocument): boolean {
    return d.method === 'ocr' || d.method === 'pdf-mixed';
  }

  // ── Persistence (browser-local, per submission) ────────────────────────────

  private get storageKey(): string {
    return `uwc-review:${this.data?.submission.broker_reference ?? 'unknown'}:${this.kind}`;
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
