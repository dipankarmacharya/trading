import { AnalyzeWorkbench } from "@/components/analyze/AnalyzeWorkbench";

export default async function AnalyzePage({
  searchParams,
}: {
  searchParams?: Promise<{ symbol?: string; setup?: string; focus?: string }>;
}) {
  const params = searchParams ? await searchParams : undefined;
  const symbol = params?.symbol?.toUpperCase();
  const setup = params?.setup;
  const focusRaw = params?.focus;
  const focus =
    focusRaw === "entry" ||
    focusRaw === "exit" ||
    focusRaw === "budget" ||
    focusRaw === "risk"
      ? focusRaw
      : "all";

  return (
    <AnalyzeWorkbench initialSymbol={symbol} initialSetup={setup} focus={focus} />
  );
}
