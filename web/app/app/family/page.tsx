import type { Metadata } from "next";
import FamilySection from "@/components/FamilySection";
import { DataNote, PageHeader } from "@/components/ui";

export const metadata: Metadata = {
  title: "Family sharing — PulseLine",
  description:
    "Invite a relative to view your reports, care plans and appointments in PulseLine. Access is read-only, per data type, and revocable at any moment.",
};

export default function FamilyPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        breadcrumbs={[{ label: "PulseLine", href: "/app" }, { label: "Family sharing" }]}
        eyebrow="My health"
        title="Family sharing"
        description="Give a relative read-only access to the parts of your health record you choose — reports, care plans and appointments. They get their own PulseLine account and can never edit or delete anything of yours."
      />

      <FamilySection />

      <DataNote>
        Your relative can withdraw from the share at any time, and so can you. Nothing here changes
        your own access, your reports or your plans — it only decides who else may look.
      </DataNote>
    </div>
  );
}
