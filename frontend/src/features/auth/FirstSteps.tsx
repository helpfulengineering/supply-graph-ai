import Link from "next/link";
import { PageHero } from "../../components/layout/PageHero";
import { PANEL } from "../../components/ui/surface";
import { SECTION_TITLE } from "../../components/ui/typography";

const STEPS = [
  { href: "/okh/new", label: "Add a design" },
  { href: "/facilities/new", label: "List a facility" },
  { href: "/okh", label: "Browse designs" },
];

const ADMIN_STEPS = [
  { href: "/settings/storage", label: "Choose where this node keeps its data" },
  { href: "/people/invites", label: "Invite people" },
  { href: "/okh/new", label: "Add a design" },
];

/** Where someone goes once their account is ready and their code is saved. */
export function FirstSteps({ admin = false }: { admin?: boolean }) {
  return (
    <>
      <PageHero title="Your account is ready" />
      <section className={PANEL}>
        <h2 className={SECTION_TITLE}>What would you like to do first?</h2>
        <ul className="mt-3 space-y-2 text-sm">
          {(admin ? ADMIN_STEPS : STEPS).map(({ href, label }) => (
            <li key={href}>
              <Link href={href} className="underline">
                {label}
              </Link>
            </li>
          ))}
        </ul>
        <p className="mt-4 text-sm text-muted-foreground">
          {admin
            ? "You are this node's admin. Settings asks for your password again before you change anything."
            : "What you add starts private. Only you can see it until you share it."}
        </p>
      </section>
    </>
  );
}
