// Shared workspace module names; the platform API is the agreement authority.
export const allModules = ["documents", "lifecycle", "leave", "attendance", "payroll", "consultants", "overtime", "payments", "performance", "recruitment", "reports"];

export function routeModules(path: string): string[] {
  const p = path.split("/").filter(Boolean);
  if (p[0] !== "app") return [];
  if (p[1] === "reports") {
    const source = ({payroll:"payroll", attendance:"attendance", leave:"leave", "leave-tracker":"leave", movement:"lifecycle"} as Record<string,string>)[p[2]];
    return ["reports", ...(source ? [source] : [])];
  }
  if (p[1] === "payroll") return ["payroll", ...(["consultants", "overtime", "payments"].includes(p[2]) ? [p[2]] : [])];
  if (p[1] === "people" && p[3] === "salary") return ["payroll"];
  if (p[1] === "people" && p[3] === "documents") return ["documents"];
  return ["documents", "lifecycle", "leave", "attendance", "performance", "recruitment"].includes(p[1]) ? [p[1]] : [];
}
