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

interface FindingsReport {
  submission: Submission;
  findings: Finding[];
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

  decisions: Record<string, string | undefined> = {};
  notes: Record<string, string> = {};
  saveStatus: Record<string, string> = {};

  submissionDecision: 'accept' | 'refer' | 'decline' | null = null;
  lastDecisionTime = '';

  readonly precedents: Precedent[] = [
    {
      ref: 'ORION-UK-TPI-2024-118',
      lob: 'Technology Professional Indemnity',
      relevant: true,
      similarity: 0.72,
      scope: 'NARROWER',
      note: "Covers newly acquired subsidiaries under UK TechPI — same line of business. But materially narrower: (a) UK/EU entities only; (b) ≤15% revenue threshold vs broker's 35%; (c) 60-day notification vs 120; (d) excludes prior acts.",
      caution: 'Approval is binding for Orion risk only; must be assessed on its own merits for any other insured.',
    },
    {
      ref: 'HELIX-UK-DO-2023-041',
      lob: 'Directors & Officers',
      relevant: false,
      similarity: 0.21,
      scope: 'N/A',
      note: 'Directors & Officers (D&O) policy — different line of business from this Technology PI submission. The approved defence-costs clause is not analogous. Should NOT be cited.',
      caution: 'Underwriting note: not transferable to a TechPI risk without separate underwriting review.',
    },
  ];

  constructor(private http: HttpClient) {}

  ngOnInit(): void {
    this.http.get<FindingsReport>('findings.json').subscribe({
      next: (d) => {
        this.data = d;
        this.activeId = d.findings[0]?.finding_id ?? null;
      },
      error: () => (this.loadError = true),
    });
  }

  get findings(): Finding[] {
    return this.data?.findings ?? [];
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

  sevLabel(sev: string): string {
    return sev === 'RED_LINE' ? 'RED LINE' : sev;
  }

  select(f: Finding): void {
    this.activeId = f.finding_id;
  }

  setDecision(f: Finding, act: string): void {
    this.decisions[f.finding_id] =
      this.decisions[f.finding_id] === act ? undefined : act;
  }

  saveNote(f: Finding): void {
    this.saveStatus[f.finding_id] =
      '✓ Saved to audit log at ' + new Date().toLocaleTimeString();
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

  decide(val: 'accept' | 'refer' | 'decline'): void {
    if (val === 'accept' && this.redLineCount > 0) {
      const ok = confirm(
        `This submission has ${this.redLineCount} unresolved RED-LINE breach(es). ` +
          `Accepting with conditions overrides the system recommendation to decline/refer. Continue?`
      );
      if (!ok) return;
    }
    this.submissionDecision = val;
    this.lastDecisionTime = new Date().toLocaleTimeString();
  }

  get decisionLabel(): string {
    switch (this.submissionDecision) {
      case 'accept': return 'ACCEPTED WITH CONDITIONS';
      case 'refer': return 'REFERRED TO COMMITTEE';
      case 'decline': return 'DECLINED';
      default: return '';
    }
  }
}
