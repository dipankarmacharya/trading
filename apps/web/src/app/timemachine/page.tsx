import { TimeMachineWorkbench } from "@/components/timemachine/TimeMachineWorkbench";

export default async function TimeMachinePage({
  searchParams,
}: {
  searchParams?: Promise<{ symbol?: string }>;
}) {
  const params = searchParams ? await searchParams : undefined;
  const symbol = params?.symbol?.toUpperCase().replace(/[^A-Z.]/g, "");
  return <TimeMachineWorkbench initialSymbol={symbol || "TSLA"} />;
}
