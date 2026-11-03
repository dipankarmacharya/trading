import { AnalyzeWorkbench } from "@/components/analyze/AnalyzeWorkbench";

/** Trade planner desk — exit plan focus within the guided workspace. */
export default async function PlanPage({
  searchParams,
}: {
  searchParams?: Promise<{ symbol?: string; setup?: string }>;
}) {
  const params = searchParams ? await searchParams : undefined;
  return (
    <AnalyzeWorkbench
      initialSymbol={params?.symbol?.toUpperCase()}
      initialSetup={params?.setup}
      focus="exit"
    />
  );
}
