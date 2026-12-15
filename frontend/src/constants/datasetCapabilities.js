export function inferDatasetCat(ds = {}) {
  const blob = `${ds.department || ""} ${ds.table_name || ""}`.toLowerCase();
  if (/(store|inventory|warehouse|stock)/.test(blob)) return "store";
  if (/(purchase|procurement|po|vendor|mrn|grn)/.test(blob)) return "purchase";
  if (/(production|quality|rejection|shift)/.test(blob)) return "production";
  if (/(sales|dispatch|order|customer|invoice|bill)/.test(blob)) return "sales";
  return "general";
}

export function analyzeDatasetCapabilities(datasets = []) {
  const buckets = new Set(["general", "office_life"]);
  const cols = new Set();

  for (const ds of datasets || []) {
    buckets.add(inferDatasetCat(ds));
    for (const col of ds.columns || []) {
      const cname = String(col?.column_name || "").trim().toLowerCase();
      if (cname && !cname.startsWith("_")) {
        cols.add(cname);
      }
    }
  }

  const hasCol = (hints = []) =>
    Array.from(cols).some((c) => hints.some((h) => c.includes(h)));

  const flags = {
    hasDate: hasCol(["date", "dt"]),
    hasParty: hasCol(["party", "customer", "vendor", "supplier"]),
    hasItem: hasCol(["item", "product"]),
    hasGst: hasCol(["cgst", "sgst", "igst", "gst", "tax"]),
    hasInvType: hasCol(["inv_type"]),
    hasTransType: hasCol(["trans_type", "itemtype"]),
    hasMrn: hasCol(["mrn", "challan"]),
    hasPo: hasCol(["po_number", "po_no", "ag_po", "po_date"]),
    hasPendingStatus: hasCol(["status", "pending"]),
    hasDispatch: hasCol(["dispatch"]),
    hasPaymentStatus: hasCol(["payment", "status"]),
    hasDeliveryDue: hasCol(["delivery", "due_date", "due", "overdue"]),
    hasGrn: hasCol(["grn"]),
    hasStock: hasCol(["stock", "inventory", "reorder"]),
    hasProduction: hasCol(["production", "reject", "rejection", "machine", "shift", "ok_qty"]),
    hasLinewise: hasCol(["unitcode", "itemmst"])
  };

  const supportsItem = (item) => {
    const bucket = item.bucket || item.categoryId;
    if (bucket && !buckets.has(bucket)) return false;
    if (!item.requires || item.requires.length === 0) return true;
    return item.requires.every((req) => Boolean(flags[req]));
  };

  return { buckets, cols, flags, supportsItem };
}
