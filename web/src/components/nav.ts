import { de } from "@/content/de";

export type NavKey = "ergebnis" | "daten" | "wind" | "betrieb";

export const NAV: { key: NavKey; href: string; label: string }[] = [
  { key: "ergebnis", href: "/", label: de.nav.ergebnis },
  { key: "daten", href: "/daten", label: de.nav.daten },
  { key: "wind", href: "/wind", label: de.nav.wind },
  { key: "betrieb", href: "/betrieb", label: de.nav.betrieb },
];
