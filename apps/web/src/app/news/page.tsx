import { ComingSoonPage } from "@/components/ui/ComingSoon";

export default function NewsPage() {
  return (
    <ComingSoonPage
      title="News & Earnings"
      availability="deferred"
      summary="Yahoo headlines, SEC 8-Ks, and analyst facts — deferred API wrap."
      beginner="SEC calls need a real user-agent in trader/config.json. This screen is not operational until the news/analyst routes ship."
    />
  );
}
