import { ChartWorkbench } from "@/components/charts/ChartWorkbench";

export default async function ChartSymbolPage({
  params,
}: {
  params: Promise<{ symbol: string }>;
}) {
  const { symbol } = await params;
  const cleaned = (symbol || "").toUpperCase().replace(/[^A-Z.]/g, "");
  return <ChartWorkbench initialSymbol={cleaned || "TSLA"} />;
}
