export const BRANCH_ALFA = "alfa_cotec_erp";
export const BRANCH_HRBL = "hrbl_alfa_cotec";

export const BRANCH_LIST = [
  {
    id: BRANCH_ALFA,
    name: "Alfa Cotec ERP",
    shortName: "Alfa Cotec",
    code: "ACI ERP",
    schema: "alfa_cotec_erp",
    subtitle: "Primary Manufacturing & ERP Unit",
    badgeClass: "bg-blue-50 text-blue-800 border-blue-200",
    activePillClass: "bg-blue-600 text-white border-blue-600 shadow-xs",
    cardAccentClass: "border-blue-200 hover:border-blue-400",
    iconBgClass: "bg-blue-600 text-white",
    dotClass: "bg-blue-500"
  },
  {
    id: BRANCH_HRBL,
    name: "HRBL ALFA COTEC",
    shortName: "HRBL Alfa Cotec",
    code: "HRBL",
    schema: "hrbl_alfa_cotec",
    subtitle: "HRBL Branch Operations",
    badgeClass: "bg-teal-50 text-teal-800 border-teal-200",
    activePillClass: "bg-teal-600 text-white border-teal-600 shadow-xs",
    cardAccentClass: "border-teal-200 hover:border-teal-400",
    iconBgClass: "bg-teal-600 text-white",
    dotClass: "bg-teal-500"
  }
];

export const BRANCH_MAP = Object.fromEntries(BRANCH_LIST.map((b) => [b.id, b]));

export function getBranchMeta(branchId) {
  return BRANCH_MAP[branchId] || BRANCH_LIST[0];
}
