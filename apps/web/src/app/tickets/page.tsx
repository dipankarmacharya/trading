import { ComingSoonPage } from "@/components/ui/ComingSoon";

export default function TicketsPage() {
  return (
    <ComingSoonPage
      title="Paper Tickets"
      availability="deferred"
      summary="Typed yes/no approval against ticket.py — deferred."
      beginner="Approvals will require an explicit typed affirmation. Phase 1 has no broker HTTP; tickets stay paper/state only when implemented."
    />
  );
}
