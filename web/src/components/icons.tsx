/** Small line icons (decorative; meaning is always carried by adjacent text). */
type P = { className?: string; size?: number };

const base = (size: number) => ({
  width: size,
  height: size,
  viewBox: "0 0 20 20",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.6,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
  focusable: false,
});

export const IconArrow = ({ className, size = 20 }: P) => (
  <svg {...base(size)} className={className}>
    <path d="M4 10h12M11 5l5 5-5 5" />
  </svg>
);
export const IconCheck = ({ className, size = 20 }: P) => (
  <svg {...base(size)} className={className}>
    <path d="M4 10.5l4 4 8-9" />
  </svg>
);
export const IconMenu = ({ className, size = 20 }: P) => (
  <svg {...base(size)} className={className}>
    <path d="M3 6h14M3 10h14M3 14h14" />
  </svg>
);
export const IconClose = ({ className, size = 20 }: P) => (
  <svg {...base(size)} className={className}>
    <path d="M5 5l10 10M15 5L5 15" />
  </svg>
);
export const IconClock = ({ className, size = 20 }: P) => (
  <svg {...base(size)} className={className}>
    <path d="M3.5 6.5A7 7 0 1 1 3 10" />
    <path d="M3 3.5v3h3M10 6v4l2.5 2" />
  </svg>
);
export const IconAlert = ({ className, size = 20 }: P) => (
  <svg {...base(size)} className={className}>
    <path d="M10 3l8 14H2L10 3z" />
    <path d="M10 8.5v3.5M10 14.5v.01" />
  </svg>
);
export const IconInfo = ({ className, size = 20 }: P) => (
  <svg {...base(size)} className={className}>
    <circle cx="10" cy="10" r="7.5" />
    <path d="M10 9v5M10 6.5v.01" />
  </svg>
);
