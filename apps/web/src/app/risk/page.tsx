import { AnalyzeWorkbench } from "@/components/analyze/AnalyzeWorkbench";

/** Risk & sizing desk — budget + risk stages. */
export default async function RiskPage({
  searchParams,
}: {
  searchParams?: Promise<{ symbol?: string; setup?: string }>;
}) {
  const params = searchParams ? await searchParams : undefined;
  return (
    <AnalyzeWorkbench
      initialSymbol={params?.symbol?.toUpperCase()}
      initialSetup={params?.setup}
      focus="risk"
    />
  );
}
