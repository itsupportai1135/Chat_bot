/**
 * Theme-synchronized light and dark studio presets for 3D Three.js chart canvases.
 */
export const STAGE_PALETTES = {
  "aci-vibrant": {
    isDark: false,
    wrapClass: "bg-gradient-to-br from-indigo-50/95 via-white to-rose-50/90 border-indigo-200/80",
    hudClass: "bg-white/95 border-indigo-200/90 text-slate-900 shadow-sm",
    hudAccentClass: "text-indigo-600",
    hudSubClass: "text-slate-500",
    btnClass: "bg-white/90 hover:bg-white border-indigo-200 text-slate-700 shadow-xs",
    footerClass: "border-indigo-100/90 text-slate-500",
    footerAccentClass: "text-indigo-600",
    gridPrimary: 0xa5b4fc,
    gridSecondary: 0xe2e8f0,
    gridOpacity: 0.65,
    floorColor: 0xf8fafc,
    floorOpacity: 0.78,
    padColor: 0xe2e8f0,
    ribbonColor: 0x6366f1,
    capColor: 0x4f46e5,
    ambientIntensity: 0.96
  },
  "ocean-teal": {
    isDark: false,
    wrapClass: "bg-gradient-to-br from-sky-50/95 via-white to-emerald-50/90 border-teal-200/80",
    hudClass: "bg-white/95 border-teal-200/90 text-slate-900 shadow-sm",
    hudAccentClass: "text-teal-700",
    hudSubClass: "text-slate-500",
    btnClass: "bg-white/90 hover:bg-white border-teal-200 text-slate-700 shadow-xs",
    footerClass: "border-teal-100/90 text-slate-500",
    footerAccentClass: "text-teal-700",
    gridPrimary: 0x5eead4,
    gridSecondary: 0xcffafe,
    gridOpacity: 0.65,
    floorColor: 0xf0fdfa,
    floorOpacity: 0.78,
    padColor: 0xccfbf1,
    ribbonColor: 0x0891b2,
    capColor: 0x0d9488,
    ambientIntensity: 0.96
  },
  "royal-sunset": {
    isDark: false,
    wrapClass: "bg-gradient-to-br from-blue-50/95 via-white to-amber-50/90 border-amber-200/80",
    hudClass: "bg-white/95 border-amber-200/90 text-slate-900 shadow-sm",
    hudAccentClass: "text-blue-700",
    hudSubClass: "text-slate-500",
    btnClass: "bg-white/90 hover:bg-white border-amber-200 text-slate-700 shadow-xs",
    footerClass: "border-amber-100/90 text-slate-500",
    footerAccentClass: "text-blue-700",
    gridPrimary: 0x93c5fd,
    gridSecondary: 0xfde68a,
    gridOpacity: 0.65,
    floorColor: 0xfffbeb,
    floorOpacity: 0.78,
    padColor: 0xe0e7ff,
    ribbonColor: 0x2563eb,
    capColor: 0x4f46e5,
    ambientIntensity: 0.96
  },
  "midnight-dark": {
    isDark: true,
    wrapClass: "bg-gradient-to-br from-[#0e1529] via-[#151e40] to-[#11182d] border-indigo-500/35",
    hudClass: "bg-slate-900/90 border-cyan-500/30 text-white shadow-lg",
    hudAccentClass: "text-cyan-300",
    hudSubClass: "text-slate-400",
    btnClass: "bg-slate-900/85 hover:bg-slate-800 border-indigo-500/35 text-slate-200",
    footerClass: "border-slate-800/80 text-slate-400",
    footerAccentClass: "text-cyan-300",
    gridPrimary: 0x38bdf8,
    gridSecondary: 0x1e293b,
    gridOpacity: 0.42,
    floorColor: 0x111a33,
    floorOpacity: 0.5,
    padColor: 0x1e293b,
    ribbonColor: 0x38bdf8,
    capColor: 0xe0f2fe,
    ambientIntensity: 0.78
  }
};

export function getStagePalette(themeId) {
  return STAGE_PALETTES[themeId] || STAGE_PALETTES["aci-vibrant"];
}
