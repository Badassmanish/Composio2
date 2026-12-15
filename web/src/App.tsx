import { useCallback, useEffect, useMemo, useState } from "react";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { ArrowUpRight, Check, Loader2, Search, ShieldAlert } from "lucide-react";

type Finding = { text: string; source_url: string; quote?: string | null };
type Section = { name: string; findings: Finding[] };
type Source = { url: string; title: string; kind: string; is_provider: boolean };
type Synthesis = {
  available: boolean;
  provider: string;
  model: string;
  sections: Section[];
  unestablished: string[];
  dropped: string[];
  note: string;
};
type Result = {
  app: { name: string; raw_input: string; canonical_domain: string; normalized_from?: string | null };
  outcome: string;
  outcome_label?: string;
  auth_type?: string;
  probe: { url: string; http_status: number | null; managed_oauth: boolean | null; auth_schemes: string[] };
  docs: { pages: { url: string }[]; attempts: { url: string; outcome: string; status_code: number | null }[]; readable: boolean; block_reason: string | null };
  guide?: { difficulty: { label: string; score: number }; requirements: { name: string; quote: { text: string; fragment_url: string } }[]; gates: { name: string; wait: { status: string; phrase?: string | null } }[] } | null;
  uncertainties: string[];
  synthesis?: Synthesis | null;
  trace: { stage: string; detail: string; elapsed_ms: number }[];
  timing: { total_ms: number };
  generated_at: string;
};
type Corpus = { searched: boolean; search_provider: string; search_note: string; sources: Source[] };

const SECTION_TITLES: Record<string, string> = {
  verdict: "Verdict",
  configure: "What you must configure",
  scopes: "Scopes",
  review_gate: "Review gate",
  gotchas: "Gotchas",
};

const EXAMPLES = ["SAP", "Airtable", "Plaid", "https://developers.notion.com/docs/authorization"];

export default function App() {
  const [query, setQuery] = useState("");
  const [phase, setPhase] = useState<"idle" | "researching" | "done" | "error">("idle");
  const [step, setStep] = useState(0);
  const [result, setResult] = useState<Result | null>(null);
  const [corpus, setCorpus] = useState<Corpus | null>(null);
  const [error, setError] = useState("");
  const [startedAt, setStartedAt] = useState<string>("");

  const steps = useMemo(() => ["Searching the web", "Reading the pages", "Synthesising the answer"], []);

  // A ?q= parameter runs the investigation on load, so a shared link is a live run.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("demo")) {
      fetch("/demo.json")
        .then((r) => r.json())
        .then((payload) => {
          setResult(payload.result as Result);
          setCorpus(payload.corpus as Corpus);
          setStartedAt(new Date().toISOString());
          setPhase("done");
        })
        .catch(() => setPhase("idle"));
      return;
    }
    const initial = params.get("q");
    if (initial) {
      setQuery(initial);
      void run(initial);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const run = useCallback(async (value: string) => {
    const q = value.trim();
    if (!q) return;
    setPhase("researching");
    setStep(0);
    setResult(null);
    setCorpus(null);
    setError("");
    setStartedAt(new Date().toISOString());
    try {
      const read = await fetch("/api/stage/read", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ query: q }),
      });
      const readJson = await read.json();
      if (readJson.error) throw new Error(readJson.error);
      setStep(2);
      setResult(readJson as Result);
      setCorpus(readJson.corpus as Corpus);
      const synth = await fetch("/api/stage/synthesize", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ result: readJson, corpus: readJson.corpus }),
      });
      const synthJson = await synth.json();
      if (synthJson.error) throw new Error(synthJson.error);
      setResult(synthJson as Result);
      setPhase("done");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setPhase("error");
    }
  }, []);

  return (
    <div className="mx-auto w-full max-w-xl px-4 pb-16 pt-8">
      <header className="mb-6">
        <div className="mb-2 inline-flex items-center gap-2 rounded-full border border-border bg-white px-3 py-1 text-[11px] font-medium text-neutral-600">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
          live research, every request
        </div>
        <h1 className="text-[26px] font-semibold leading-tight tracking-[-0.02em] text-ink">
          OAuth Integration Investigator
        </h1>
        <p className="mt-2 text-[15px] leading-relaxed text-neutral-600">
          What it takes to get an app's OAuth into production: managed or bring your own, what to
          configure, which scopes bite, what review stands in the way, and what trips people up.
          Every line carries the source it came from.
        </p>
      </header>

      <Card className="mb-4 border-border shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
        <CardContent className="p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              run(query);
            }}
            className="flex flex-col gap-2 sm:flex-row"
          >
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-neutral-400" />
              <Input
                value={query}
                onChange={(e: React.ChangeEvent<HTMLInputElement>) => setQuery(e.target.value)}
                placeholder="App name or docs URL"
                className="h-12 rounded-xl pl-9 text-[16px]"
                aria-label="App name or documentation URL"
              />
            </div>
            <Button
              type="submit"
              disabled={phase === "researching" || !query.trim()}
              className="h-12 rounded-xl px-5 text-[16px] font-semibold"
            >
              {phase === "researching" ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : null}
              Investigate
            </Button>
          </form>
          {phase === "idle" && (
            <div className="mt-3 flex flex-wrap gap-2">
              {EXAMPLES.map((example) => (
                <button
                  key={example}
                  type="button"
                  onClick={() => {
                    setQuery(example);
                    run(example);
                  }}
                  className="rounded-full border border-border bg-white px-3 py-1.5 text-[13px] text-neutral-700 transition hover:border-neutral-300 hover:bg-neutral-50"
                >
                  {example}
                </button>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {phase === "idle" && <EmptyState />}
      {phase === "researching" && <Researching steps={steps} step={step} />}
      {phase === "error" && <Failure message={error} onRetry={() => run(query)} />}
      {phase === "done" && result && <ResultCard result={result} corpus={corpus} startedAt={startedAt} />}

      <p className="mt-10 text-[12px] leading-relaxed text-neutral-500">
        No OAuth app is registered and no review is submitted, so every verdict says
        console-test-pending. Claims are synthesised from fetched pages; anything the sources do not
        establish is listed as not established rather than guessed.
      </p>
    </div>
  );
}

function EmptyState() {
  return (
    <Card className="border-dashed border-border bg-white/60">
      <CardHeader className="pb-2">
        <CardTitle className="text-[15px]">Nothing investigated yet</CardTitle>
        <CardDescription className="text-[14px] leading-relaxed">
          Type an app name or paste a documentation URL. The investigator searches the web, reads the
          pages it finds, and returns the setup path with sources you can open.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 pt-2">
        {["Verdict: managed by Composio, or register your own", "What you must configure before tokens flow", "Scopes, review gates and the gotchas that get people rejected"].map(
          (line) => (
            <div key={line} className="flex items-start gap-2 text-[14px] text-neutral-600">
              <Check className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              <span>{line}</span>
            </div>
          ),
        )}
      </CardContent>
    </Card>
  );
}

function Researching({ steps, step }: { steps: string[]; step: number }) {
  return (
    <Card className="overflow-hidden">
      <CardHeader className="pb-3">
        <CardTitle className="flex items-center gap-2 text-[15px]">
          <Loader2 className="h-4 w-4 animate-spin text-accent" />
          Researching now
        </CardTitle>
        <CardDescription className="text-[13px]">Live search, live fetch, live synthesis. Nothing is replayed from a library.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {steps.map((label, index) => {
          const state = index < step ? "done" : index === step ? "active" : "todo";
          return (
            <div key={label} className="flex items-center gap-3">
              <div
                className={
                  "flex h-6 w-6 items-center justify-center rounded-full text-[11px] font-semibold " +
                  (state === "done"
                    ? "bg-emerald-100 text-emerald-700"
                    : state === "active"
                      ? "bg-accent text-white"
                      : "bg-neutral-100 text-neutral-400")
                }
              >
                {state === "done" ? <Check className="h-3.5 w-3.5" /> : index + 1}
              </div>
              <span className={"text-[14px] " + (state === "todo" ? "text-neutral-400" : "text-ink")}>{label}</span>
            </div>
          );
        })}
        <div className="space-y-2 pt-2">
          <Skeleton className="h-3 w-11/12 rounded-full" />
          <Skeleton className="h-3 w-9/12 rounded-full" />
          <Skeleton className="h-3 w-10/12 rounded-full" />
        </div>
      </CardContent>
    </Card>
  );
}

function Failure({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <Card className="border-red-200 bg-red-50/60">
      <CardHeader className="pb-2">
        <CardTitle className="flex items-center gap-2 text-[15px] text-red-800">
          <ShieldAlert className="h-4 w-4" />
          The investigation did not finish
        </CardTitle>
        <CardDescription className="text-[13px] text-red-700">
          Nothing was invented to fill the gap. The message below is what the pipeline returned.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <pre className="whitespace-pre-wrap break-words rounded-lg bg-white/80 p-3 text-[12px] text-red-900">{message}</pre>
        <Button variant="outline" className="h-11 rounded-xl" onClick={onRetry}>
          Try again
        </Button>
      </CardContent>
    </Card>
  );
}

function ResultCard({ result, corpus, startedAt }: { result: Result; corpus: Corpus | null; startedAt: string }) {
  const synthesis = result.synthesis;
  const sections = synthesis?.sections ?? [];
  const managed = result.probe.managed_oauth;
  return (
    <div className="animate-fade-up space-y-4">
      <Card className="overflow-hidden">
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="secondary" className="rounded-full px-2.5 py-1 text-[11px] font-semibold">
              {result.outcome}
            </Badge>
            <Badge
              variant="outline"
              className={
                "rounded-full px-2.5 py-1 text-[11px] font-semibold " +
                (managed ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-amber-200 bg-amber-50 text-amber-800")
              }
            >
              {managed ? "Composio-managed OAuth" : "Register your own app"}
            </Badge>
            {result.auth_type ? (
              <Badge variant="outline" className="rounded-full border-neutral-300 px-2.5 py-1 text-[11px] font-semibold text-neutral-700">
                {result.auth_type}
              </Badge>
            ) : null}
            <span className="rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800">
              console-test-pending
            </span>
          </div>
          <CardTitle className="mt-2 text-[20px] tracking-[-0.01em]">{result.app.name || result.app.raw_input}</CardTitle>
          <CardDescription className="text-[13px]">
            Researched live at {new Date(startedAt).toLocaleTimeString()} · {result.timing.total_ms} ms in the engine
            {corpus?.search_provider === "tavily" ? ` · ${corpus.sources.length} sources` : ""}
          </CardDescription>
        </CardHeader>
      </Card>

      {synthesis && !synthesis.available && (
        <Card className="border-amber-200 bg-amber-50/60">
          <CardContent className="p-4 text-[13px] leading-relaxed text-amber-900">{synthesis.note}</CardContent>
        </Card>
      )}

      {sections.map((section) => (
        <Card key={section.name}>
          <CardHeader className="pb-2">
            <CardTitle className="text-[15px]">{SECTION_TITLES[section.name] ?? section.name}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {section.findings.map((finding, index) => (
              <div key={index} className="text-[14px] leading-relaxed">
                <p className="text-ink">{finding.text}</p>
                <a
                  href={finding.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="mt-1 inline-flex min-h-[24px] items-center gap-1 text-[12px] font-medium text-accent hover:underline"
                >
                  {hostOf(finding.source_url)}
                  <ArrowUpRight className="h-3 w-3" />
                </a>
              </div>
            ))}
          </CardContent>
        </Card>
      ))}

      {result.guide && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[15px]">Quoted evidence</CardTitle>
            <CardDescription className="text-[13px]">Verbatim sentences from the provider's own docs, each linking to the sentence.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {result.guide.requirements.map((requirement) => (
              <a
                key={requirement.name}
                href={requirement.quote.fragment_url}
                target="_blank"
                rel="noopener noreferrer"
                className="block rounded-xl border border-border p-3 text-[13px] leading-relaxed transition hover:border-neutral-300 hover:bg-neutral-50"
              >
                <span className="font-semibold">{requirement.name}</span>
                <span className="mt-1 block italic text-neutral-700">"{requirement.quote.text}"</span>
              </a>
            ))}
            {result.guide.gates.map((gate) => (
              <div key={gate.name} className="rounded-xl border border-border p-3 text-[13px]">
                <span className="font-semibold">{gate.name}</span>
                <span className="mt-1 block text-neutral-700">
                  wait: {gate.wait.status === "stated" && gate.wait.phrase ? gate.wait.phrase : "wait not stated in docs"}
                </span>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {synthesis?.unestablished?.length ? (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[15px]">Not established</CardTitle>
            <CardDescription className="text-[13px]">The sources did not answer these. They are open questions, not claims.</CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2 text-[14px] text-neutral-700">
              {synthesis.unestablished.map((item) => (
                <li key={item} className="flex gap-2">
                  <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-neutral-400" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}

      <Card>
        <CardHeader className="pb-0">
          <CardTitle className="text-[15px]">Sources</CardTitle>
        </CardHeader>
        <CardContent className="pt-2">
          {(corpus?.sources ?? []).map((source) => (
            <a
              key={source.url}
              href={source.url}
              target="_blank"
              rel="noopener noreferrer"
              className="flex min-h-[44px] items-center justify-between gap-3 border-b border-border py-2 text-[13px] last:border-b-0"
            >
              <span className="min-w-0 flex-1 truncate text-ink">{source.title || source.url}</span>
              <span className="shrink-0 rounded-full bg-neutral-100 px-2 py-0.5 text-[11px] text-neutral-600">{source.kind}</span>
            </a>
          ))}
          {!corpus?.sources?.length && <p className="text-[13px] text-neutral-500">No sources were fetched.</p>}
        </CardContent>
      </Card>

      <Accordion type="single" collapsible>
        <AccordionItem value="audit" className="rounded-xl border border-border bg-white px-4">
          <AccordionTrigger className="min-h-[44px] text-[14px] font-medium hover:no-underline">
            Audit trail · {result.trace.length} steps · {result.docs.attempts.length} URLs tried
          </AccordionTrigger>
          <AccordionContent>
            <div className="space-y-3 pb-2">
              {result.trace.map((entry, index) => (
                <div key={index} className="text-[12px] leading-relaxed">
                  <span className="font-semibold uppercase tracking-wide text-neutral-500">{entry.stage}</span>
                  <span className="ml-2 text-neutral-400">{entry.elapsed_ms} ms</span>
                  <p className="mt-0.5 text-neutral-700">{entry.detail}</p>
                </div>
              ))}
              <Separator />
              {result.docs.attempts.map((attempt) => (
                <p key={attempt.url} className="break-words font-mono text-[11px] text-neutral-600">
                  {attempt.outcome} {attempt.status_code ?? ""} {attempt.url}
                </p>
              ))}
            </div>
          </AccordionContent>
        </AccordionItem>
      </Accordion>
    </div>
  );
}

function hostOf(url: string) {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}
