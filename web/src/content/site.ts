/**
 * Descriptive master data the public API does not expose (names, coordinates, rotor size).
 * Used for labels and the elevation drawing only; no result is computed from these values.
 * IDs and versions shown on the page come from the API (`master_versions`).
 */
export const SITE = {
  siteName: "Windpark Spreewald",
  mastName: "Messmast Spreewald",
  mastCoordinates: "51,8732 N · 14,0412 E",
  rotorDiameterM: 136,
} as const;
