import { ComingSoonPage } from "@/components/ui/ComingSoon";

export default function JournalPage() {
  return (
    <ComingSoonPage
      title="Trading Journal"
      availability="deferred"
      summary="Paper fills and notes — deferred until broker journaling lands."
      beginner="No fill data is fabricated here. The journal will only show records the system actually wrote."
    />
  );
}
