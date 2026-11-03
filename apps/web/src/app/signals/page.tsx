import { AnalyzeWorkbench } from "@/components/analyze/AnalyzeWorkbench";

/** Entry desk — same workspace focused on entry check. */
export default async function SignalsPage({
  searchParams,
}: {
  searchParams?: Promise<{ symbol?: string; setup?: string }>;
}) {
  const params = searchParams ? await searchParams : undefined;
  return (
    <AnalyzeWorkbench
      initialSymbol={params?.symbol?.toUpperCase()}
      initialSetup={params?.setup}
      focus="entry"
    />
  );
}
