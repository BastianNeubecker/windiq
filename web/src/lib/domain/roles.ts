/**
 * Role views. Every role shows every number; a role only changes the order of the sections and
 * which key figure is the hero. Section numbers are assigned per view, in display order.
 */
export const ROLES = ["uebersicht", "gutachter", "projektierer", "bank", "betrieb"] as const;
export type Role = (typeof ROLES)[number];

export type SectionId =
  | "herleitung"
  | "messaufbau"
  | "monatsertrag"
  | "windrose"
  | "datenqualitaet"
  | "aenderungen"
  | "betrieb";

/** Audience of each section, shown in the "Für" cell of its header. */
export const SECTION_AUDIENCE: Record<SectionId, Role[]> = {
  herleitung: ["gutachter", "bank"],
  messaufbau: ["gutachter", "projektierer"],
  monatsertrag: ["projektierer"],
  windrose: ["projektierer"],
  datenqualitaet: ["gutachter", "bank"],
  aenderungen: ["gutachter"],
  betrieb: ["betrieb"],
};

/** Month and wind rose always appear side by side, in this order. */
const PAIR: [SectionId, SectionId] = ["monatsertrag", "windrose"];

const ORDER: Record<Role, SectionId[]> = {
  uebersicht: ["herleitung", "messaufbau", "monatsertrag", "windrose", "datenqualitaet", "aenderungen", "betrieb"],
  gutachter: ["herleitung", "messaufbau", "datenqualitaet", "aenderungen", "monatsertrag", "windrose", "betrieb"],
  projektierer: ["messaufbau", "monatsertrag", "windrose", "herleitung", "datenqualitaet", "aenderungen", "betrieb"],
  bank: ["herleitung", "datenqualitaet", "aenderungen", "messaufbau", "monatsertrag", "windrose", "betrieb"],
  betrieb: ["betrieb", "datenqualitaet", "aenderungen", "herleitung", "messaufbau", "monatsertrag", "windrose"],
};

export function parseRole(value: string | string[] | undefined): Role {
  const v = Array.isArray(value) ? value[0] : value;
  return (ROLES as readonly string[]).includes(v ?? "") ? (v as Role) : "uebersicht";
}

export type Block =
  | { kind: "single"; id: SectionId; number: string }
  | { kind: "pair"; ids: [SectionId, SectionId]; numbers: [string, string] };

const pad = (n: number) => String(n).padStart(2, "0");

/**
 * Display blocks for a role. Number 01 belongs to the key figures (no header), sections start
 * at 02 and the method footer takes the number after the last section.
 */
export function layoutFor(role: Role): { blocks: Block[]; methodNumber: string } {
  const order = ORDER[role];
  const blocks: Block[] = [];
  let n = 2;
  for (let i = 0; i < order.length; i++) {
    const id = order[i]!;
    if (id === PAIR[0] && order[i + 1] === PAIR[1]) {
      blocks.push({ kind: "pair", ids: PAIR, numbers: [pad(n), pad(n + 1)] });
      n += 2;
      i += 1;
    } else {
      blocks.push({ kind: "single", id, number: pad(n) });
      n += 1;
    }
  }
  return { blocks, methodNumber: pad(n) };
}

export function sectionOrder(role: Role): SectionId[] {
  return [...ORDER[role]];
}
