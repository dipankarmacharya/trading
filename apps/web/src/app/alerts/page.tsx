import { ComingSoonPage } from "@/components/ui/ComingSoon";

export default function AlertsPage() {
  return (
    <ComingSoonPage
      title="Alerts"
      availability="deferred"
      summary="Alert rules and quote checks — deferred beyond API smoke clock."
      beginner="Only a ToolRunner smoke clock exists today. Alert management UI waits for a dedicated alerts API surface."
    />
  );
}
