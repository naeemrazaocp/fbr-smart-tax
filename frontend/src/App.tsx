import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";

type Role = "owner" | "admin" | "accountant" | "staff" | "viewer";
type Tenant = { id: string; name: string; slug: string; legal_name?: string; tax_registration_number?: string; status: string };
type Membership = { id: number; tenant: Tenant; role: Role; is_active: boolean; created_at: string };
type Member = { id: number; email: string; username: string; role: Role; is_active: boolean; created_at: string };
type Invitation = { id: number; email: string; role: Role; created_at: string; expires_at: string; accepted_at: string | null; revoked_at: string | null };
type Tokens = { access: string; refresh: string };

type BankStatement = { id: number; statement_number: string; cash_bank_account_name: string; start_date: string; end_date: string; opening_balance: string; closing_balance: string; status: string; total_lines: number; matched_lines: number; unmatched_lines: number; statement_movement: string; book_movement: string; expected_bank_closing_balance: string; expected_book_closing_balance: string; difference: string };
type BankLine = { id: number; transaction_date: string; description: string; reference: string; amount: string; status: string; matched_journal_line_id: number | null };
type MatchSuggestion = { journal_line: number; entry_number: string; entry_date: string; description: string; amount: string; reference_match: boolean };
type ProfitLossReport = { total_income: string; total_expenses: string; net_profit: string; income: { code: string; name: string; amount: string }[]; expenses: { code: string; name: string; amount: string }[] };
type FinancialKpiMetric = { value_percent: string | null; numerator: string; denominator: string; formula: string };
type ComparativeFinancialKpiRatios = {
  current_period: { start_date: string; end_date: string };
  previous_period: { start_date: string; end_date: string };
  metrics: Record<"net_profit_margin" | "expense_to_income" | "liabilities_to_assets" | "equity_to_assets" | "return_on_average_assets", ComparativeMetric & { formula: string }>;
  percentage_note: string;
  notes: string[];
};
type FinancialKpiTrend = {
  start_date: string; end_date: string; period_count: number;
  periods: { label: string; start_date: string; end_date: string;
    metrics: Record<"net_profit_margin" | "expense_to_income" | "liabilities_to_assets" | "equity_to_assets" | "return_on_average_assets", string | null>;
    income: string; expenses: string; net_profit: string;
  }[];
  notes: string[];
};
type FinancialKpiRatios = {
  period: { start_date: string; end_date: string };
  totals: { income: string; expenses: string; net_profit: string; opening_assets: string; closing_assets: string; liabilities: string; equity_including_earnings: string };
  metrics: {
    net_profit_margin: FinancialKpiMetric;
    expense_to_income: FinancialKpiMetric;
    liabilities_to_assets: FinancialKpiMetric;
    equity_to_assets: FinancialKpiMetric;
    return_on_average_assets: FinancialKpiMetric;
  };
  notes: string[];
};
type ComparativeMetric = { current: string; previous: string; variance: string; variance_percent: string | null };
type ComparativeProfitLoss = { current_period: { start_date: string; end_date: string }; previous_period: { start_date: string; end_date: string }; income: ComparativeMetric; expenses: ComparativeMetric; net_profit: ComparativeMetric; accounts: { account_id: number; code: string; name: string; category: string; current: string; previous: string; variance: string; variance_percent: string | null }[]; percentage_note: string };
type TrialBalanceMovement = { start_date: string; end_date: string; accounts: { account_id: number; account_code: string; account_name: string; account_type: string; opening_debit: string; opening_credit: string; period_debit: string; period_credit: string; closing_debit: string; closing_credit: string }[]; opening_debit: string; opening_credit: string; period_debit: string; period_credit: string; closing_debit: string; closing_credit: string; opening_is_balanced: boolean; period_is_balanced: boolean; closing_is_balanced: boolean; posted_entries_only: boolean };
type ComparativeCashFlow = { current_period: { start_date: string; end_date: string }; previous_period: { start_date: string; end_date: string }; metrics: Record<"opening_cash_and_bank" | "operating_cash_flow" | "investing_cash_flow" | "financing_cash_flow" | "unclassified_cash_flow" | "net_change_in_cash" | "closing_cash_and_bank", ComparativeMetric>; percentage_note: string; classification_note: string };
type ComparativeTrialBalance = { current_period: { start_date: string; end_date: string }; previous_period: { start_date: string; end_date: string }; current_as_of_date: string; previous_as_of_date: string; current_totals: { debit: string; credit: string; is_balanced: boolean }; previous_totals: { debit: string; credit: string; is_balanced: boolean }; accounts: { account_id: number; code: string; name: string; category: string; current: string; previous: string; variance: string; variance_percent: string | null }[]; percentage_note: string; posted_entries_only: boolean };
type ComparativeBalanceSheet = { current_as_of_date: string; previous_as_of_date: string; assets: ComparativeMetric; liabilities: ComparativeMetric; equity: ComparativeMetric; accounts: { account_id: number; code: string; name: string; category: string; current: string; previous: string; variance: string; variance_percent: string | null }[]; percentage_note: string };
type BalanceSheetReport = { total_assets: string; total_liabilities: string; total_equity: string; current_and_accumulated_earnings: string; total_liabilities_and_equity: string; is_balanced: boolean; assets: { code: string; name: string; balance: string }[]; liabilities: { code: string; name: string; balance: string }[]; equity: { code: string; name: string; balance: string }[] };
type CashFlowReport = { opening_cash_and_bank: string; operating_cash_flow: string; investing_cash_flow: string; financing_cash_flow: string; unclassified_cash_flow: string; net_change_in_cash: string; closing_cash_and_bank: string; classification_note: string };
type CashFlowTrend = {
  start_date: string; end_date: string; period_count: number;
  periods: { label: string; start_date: string; end_date: string; opening_cash_and_bank: string;
    operating_cash_flow: string; investing_cash_flow: string; financing_cash_flow: string;
    unclassified_cash_flow: string; net_change_in_cash: string; closing_cash_and_bank: string;
  }[];
  classification_note: string; posted_entries_only: boolean;
};
type AuditEvent = { id: number; actor: number | null; actor_email: string | null; action: string; object_type: string; object_id: string; metadata: Record<string, unknown>; created_at: string };
type AuditTrailPage = { count: number; limit: number; offset: number; results: AuditEvent[] };
type LedgerAccount = { id: number; code: string; name: string; account_type: string; is_active: boolean };
type AccountLedger = { account_id: number; account_code: string; account_name: string; opening_balance_debit_positive: string; closing_balance_debit_positive: string; entries: { entry_id: number; entry_number: string; entry_date: string; narration: string; description: string; debit: string; credit: string; running_balance: string }[] };
type GeneralLedger = { start_date: string | null; end_date: string | null; entries: { entry_id: number; entry_number: string; entry_date: string; narration: string; account_id: number; account_code: string; account_name: string; description: string; debit: string; credit: string }[] };


const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");
const roleLabels: Record<Role, string> = {
  owner: "Owner", admin: "Administrator", accountant: "Accountant", staff: "Staff", viewer: "Viewer",
};

type StoredTokens = { access: string; refresh: string };

function readStoredTokens(): StoredTokens | null {
  try {
    const raw = sessionStorage.getItem("fbr-smart-tax-tokens");
    return raw ? JSON.parse(raw) as StoredTokens : null;
  } catch {
    sessionStorage.removeItem("fbr-smart-tax-tokens");
    return null;
  }
}

async function refreshAccessToken(): Promise<string | null> {
  const stored = readStoredTokens();
  if (!stored?.refresh) return null;
  const response = await fetch(`${API_BASE}/auth/token/refresh/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh: stored.refresh }),
  });
  if (!response.ok) {
    sessionStorage.removeItem("fbr-smart-tax-tokens");
    window.dispatchEvent(new Event("fbr-auth-expired"));
    return null;
  }
  const result = await response.json() as { access: string; refresh?: string };
  const updated = { access: result.access, refresh: result.refresh || stored.refresh };
  sessionStorage.setItem("fbr-smart-tax-tokens", JSON.stringify(updated));
  return updated.access;
}

async function api<T>(path: string, token?: string, options: RequestInit = {}): Promise<T> {
  const send = async (access?: string) => {
    const headers = new Headers(options.headers);
    headers.set("Content-Type", "application/json");
    if (access) headers.set("Authorization", `Bearer ${access}`);
    return fetch(`${API_BASE}${path}`, { ...options, headers });
  };
  const storedAccess = readStoredTokens()?.access;
  let response = await send(storedAccess || token);
  if (response.status === 401 && (token || storedAccess) && !path.includes("/auth/token/refresh/")) {
    const refreshed = await refreshAccessToken();
    if (refreshed) response = await send(refreshed);
  }
  const raw = await response.text();
  let data: unknown = null;
  try { data = raw ? JSON.parse(raw) : null; } catch { data = raw; }
  if (!response.ok) {
    const detail = typeof data === "object" && data !== null
      ? ("detail" in data ? String((data as { detail: unknown }).detail) : JSON.stringify(data))
      : String(data || response.statusText);
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return data as T;
}

function App() {
  const [tokens, setTokens] = useState<Tokens | null>(() => {
    return readStoredTokens();
  });
  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [members, setMembers] = useState<Member[]>([]);
  const [invitations, setInvitations] = useState<Invitation[]>([]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [username, setUsername] = useState("");
  const [phone, setPhone] = useState("");
  const [isRegister, setIsRegister] = useState(false);
  const [tenantName, setTenantName] = useState("");
  const [tenantSlug, setTenantSlug] = useState("");
  const [legalName, setLegalName] = useState("");
  const [taxNumber, setTaxNumber] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<Role>("staff");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [inviteToken, setInviteToken] = useState(() => new URLSearchParams(window.location.search).get("token") || "");
  const [bankStatements, setBankStatements] = useState<BankStatement[]>([]);
  const [activeStatementId, setActiveStatementId] = useState<number | null>(null);
  const [bankLines, setBankLines] = useState<BankLine[]>([]);
  const [suggestions, setSuggestions] = useState<Record<number, MatchSuggestion[]>>({});
  const [bankBusy, setBankBusy] = useState(false);
  const [reportStartDate, setReportStartDate] = useState(() => `${new Date().getFullYear()}-01-01`);
  const [reportEndDate, setReportEndDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [profitLossReport, setProfitLossReport] = useState<ProfitLossReport | null>(null);
  const [balanceSheetReport, setBalanceSheetReport] = useState<BalanceSheetReport | null>(null);
  const [cashFlowReport, setCashFlowReport] = useState<CashFlowReport | null>(null);
  const [cashFlowTrend, setCashFlowTrend] = useState<CashFlowTrend | null>(null);
  const [cashFlowTrendBusy, setCashFlowTrendBusy] = useState(false);
  const [cashFlowTrendExportBusy, setCashFlowTrendExportBusy] = useState(false);
  const [reportsBusy, setReportsBusy] = useState(false);
  const [financialStatementsExportBusy, setFinancialStatementsExportBusy] = useState(false);
  const [comparativeProfitLoss, setComparativeProfitLoss] = useState<ComparativeProfitLoss | null>(null);
  const [comparativeBusy, setComparativeBusy] = useState(false);
  const [comparativeBalanceSheet, setComparativeBalanceSheet] = useState<ComparativeBalanceSheet | null>(null);
  const [comparativeTrialBalance, setComparativeTrialBalance] = useState<ComparativeTrialBalance | null>(null);
  const [comparativeTrialBalanceBusy, setComparativeTrialBalanceBusy] = useState(false);
  const [comparativeTrialBalanceExportBusy, setComparativeTrialBalanceExportBusy] = useState(false);
  const [comparativeBalanceBusy, setComparativeBalanceBusy] = useState(false);
  const [comparativeCashFlow, setComparativeCashFlow] = useState<ComparativeCashFlow | null>(null);
  const [comparativeCashFlowBusy, setComparativeCashFlowBusy] = useState(false);
  const [comparativeReportsBusy, setComparativeReportsBusy] = useState(false);
  const [financialKpis, setFinancialKpis] = useState<FinancialKpiRatios | null>(null);
  const [financialKpisBusy, setFinancialKpisBusy] = useState(false);
  const [comparativeFinancialKpis, setComparativeFinancialKpis] = useState<ComparativeFinancialKpiRatios | null>(null);
  const [comparativeFinancialKpisBusy, setComparativeFinancialKpisBusy] = useState(false);
  const [financialKpiTrend, setFinancialKpiTrend] = useState<FinancialKpiTrend | null>(null);
  const [financialKpiTrendBusy, setFinancialKpiTrendBusy] = useState(false);
  const [financialKpiTrendExportBusy, setFinancialKpiTrendExportBusy] = useState(false);
  const [trialBalanceStartDate, setTrialBalanceStartDate] = useState(() => `${new Date().getFullYear()}-01-01`);
  const [trialBalanceEndDate, setTrialBalanceEndDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [trialBalanceExportBusy, setTrialBalanceExportBusy] = useState(false);
  const [trialBalanceMovement, setTrialBalanceMovement] = useState<TrialBalanceMovement | null>(null);
  const [trialBalanceMovementBusy, setTrialBalanceMovementBusy] = useState(false);
  const [trialBalanceMovementExportBusy, setTrialBalanceMovementExportBusy] = useState(false);
  const [ledgerAccounts, setLedgerAccounts] = useState<LedgerAccount[]>([]);
  const [ledgerAccountId, setLedgerAccountId] = useState("");
  const [ledgerStartDate, setLedgerStartDate] = useState(() => `${new Date().getFullYear()}-01-01`);
  const [ledgerEndDate, setLedgerEndDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [accountLedger, setAccountLedger] = useState<AccountLedger | null>(null);
  const [ledgerBusy, setLedgerBusy] = useState(false);
  const [accountLedgerExportBusy, setAccountLedgerExportBusy] = useState(false);
  const [generalLedgerStart, setGeneralLedgerStart] = useState(() => `${new Date().getFullYear()}-01-01`);
  const [generalLedgerEnd, setGeneralLedgerEnd] = useState(() => new Date().toISOString().slice(0, 10));
  const [generalLedger, setGeneralLedger] = useState<GeneralLedger | null>(null);
  const [generalLedgerBusy, setGeneralLedgerBusy] = useState(false);
  const [generalLedgerExportBusy, setGeneralLedgerExportBusy] = useState(false);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [auditCount, setAuditCount] = useState(0);
  const [auditAction, setAuditAction] = useState("");
  const [auditObjectType, setAuditObjectType] = useState("");
  const [auditObjectId, setAuditObjectId] = useState("");
  const [auditStartDate, setAuditStartDate] = useState("");
  const [auditEndDate, setAuditEndDate] = useState("");
  const [auditOffset, setAuditOffset] = useState(0);
  const [auditBusy, setAuditBusy] = useState(false);
  const [auditExportBusy, setAuditExportBusy] = useState(false);
  const auditPageSize = 25;


  const selected = useMemo(() => memberships.find((m) => m.tenant.id === selectedId) || memberships[0], [memberships, selectedId]);
  const canManage = selected?.role === "owner" || selected?.role === "admin";
  const canManageTreasury = canManage || selected?.role === "accountant";
  const canViewAudit = canManageTreasury;
  const isOwner = selected?.role === "owner";

  const reportError = (e: unknown) => {
    setError(e instanceof Error ? e.message : "An unexpected error occurred.");
    setNotice("");
  };

  const loadTenants = useCallback(async (access: string) => {
    const data = await api<Membership[]>("/tenants/", access);
    setMemberships(data);
    setSelectedId((current) => data.some((m) => m.tenant.id === current) ? current : data[0]?.tenant.id || "");
  }, []);

  const loadWorkspace = useCallback(async (access: string, tenantId: string) => {
    if (!tenantId) { setMembers([]); setInvitations([]); return; }
    const [memberData, invitationData] = await Promise.all([
      api<Member[]>(`/tenants/${tenantId}/members/`, access),
      api<Invitation[]>(`/tenants/${tenantId}/invitations/`, access),
    ]);
    setMembers(memberData);
    setInvitations(invitationData);
  }, []);

  useEffect(() => {
    if (!tokens) {
      setMemberships([]);
      return;
    }
    loadTenants(tokens.access).catch((e) => {
      reportError(e);
      if (String(e).includes("401")) logout();
    });
  }, [tokens, loadTenants]);

  useEffect(() => {
    const handleExpiredSession = () => logout();
    window.addEventListener("fbr-auth-expired", handleExpiredSession);
    return () => window.removeEventListener("fbr-auth-expired", handleExpiredSession);
  }, []);

  useEffect(() => {
    if (tokens && selected?.tenant.id && (selected.role === "owner" || selected.role === "admin")) {
      loadWorkspace(tokens.access, selected.tenant.id).catch(reportError);
    } else {
      setMembers([]);
      setInvitations([]);
    }
  }, [tokens, selected?.tenant.id, selected?.role, loadWorkspace]);


  const loadBankStatements = useCallback(async (access: string, tenantId: string) => {
    const rows = await api<BankStatement[]>(`/tenants/${tenantId}/treasury/bank-statements/dashboard/`, access);
    setBankStatements(rows);
    setActiveStatementId((current) => rows.some((row) => row.id === current) ? current : rows[0]?.id ?? null);
  }, []);

  const loadBankLines = useCallback(async (access: string, tenantId: string, statementId: number) => {
    const rows = await api<BankLine[]>(`/tenants/${tenantId}/treasury/bank-statements/${statementId}/lines/`, access);
    setBankLines(rows);
    setSuggestions({});
  }, []);

  useEffect(() => {
    if (!tokens || !selected?.tenant.id) {
      setBankStatements([]); setBankLines([]); setActiveStatementId(null); return;
    }
    loadBankStatements(tokens.access, selected.tenant.id).catch(reportError);
  }, [tokens, selected?.tenant.id, loadBankStatements]);

  useEffect(() => {
    if (!tokens || !selected?.tenant.id || !activeStatementId) { setBankLines([]); return; }
    loadBankLines(tokens.access, selected.tenant.id, activeStatementId).catch(reportError);
  }, [tokens, selected?.tenant.id, activeStatementId, loadBankLines]);

  async function findSuggestions(line: BankLine) {
    if (!tokens || !selected || !activeStatementId) return;
    setBankBusy(true); setError(""); setNotice("");
    try {
      const result = await api<{ suggestions: MatchSuggestion[] }>(
        `/tenants/${selected.tenant.id}/treasury/bank-statements/${activeStatementId}/lines/${line.id}/suggestions/`, tokens.access);
      setSuggestions((current) => ({ ...current, [line.id]: result.suggestions }));
    } catch (e) { reportError(e); }
    finally { setBankBusy(false); }
  }

  async function confirmMatch(line: BankLine, candidate: MatchSuggestion) {
    if (!tokens || !selected || !activeStatementId) return;
    setBankBusy(true); setError(""); setNotice("");
    try {
      await api(`/tenants/${selected.tenant.id}/treasury/bank-statements/${activeStatementId}/lines/${line.id}/match/`, tokens.access,
        { method: "POST", body: JSON.stringify({ journal_line: candidate.journal_line }) });
      await loadBankLines(tokens.access, selected.tenant.id, activeStatementId);
      await loadBankStatements(tokens.access, selected.tenant.id);
      setNotice("Bank statement line matched after your approval.");
    } catch (e) { reportError(e); }
    finally { setBankBusy(false); }
  }

  async function reconcileBankStatement() {
    if (!tokens || !selected || !activeStatementId) return;
    setBankBusy(true); setError(""); setNotice("");
    try {
      const result = await api<{ status: string; message?: string }>(
        `/tenants/${selected.tenant.id}/treasury/bank-statements/${activeStatementId}/reconcile/`, tokens.access, { method: "POST" });
      if (result.status === "reconciled") setNotice("Statement successfully reconciled and locked.");
      else setNotice(result.message || "The statement still has a balance difference.");
      await loadBankStatements(tokens.access, selected.tenant.id);
    } catch (e) { reportError(e); }
    finally { setBankBusy(false); }
  }

  async function loadAuditTrail(event?: FormEvent<HTMLFormElement>, nextOffset = 0) {
    event?.preventDefault();
    if (!tokens || !selected || !canViewAudit) return;
    if (auditStartDate && auditEndDate && auditStartDate > auditEndDate) {
      setError("Audit start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setAuditBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams({ limit: String(auditPageSize), offset: String(nextOffset) });
    if (auditAction.trim()) params.set("action", auditAction.trim());
    if (auditObjectType.trim()) params.set("object_type", auditObjectType.trim());
    if (auditObjectId.trim()) params.set("object_id", auditObjectId.trim());
    if (auditStartDate) params.set("start_date", auditStartDate);
    if (auditEndDate) params.set("end_date", auditEndDate);
    try {
      const page = await api<AuditTrailPage>(`/tenants/${selected.tenant.id}/accounting/audit-trail/?${params.toString()}`, tokens.access);
      setAuditEvents(page.results);
      setAuditCount(page.count);
      setAuditOffset(page.offset);
      setNotice("Audit trail loaded. Events are displayed newest first.");
    } catch (e) { reportError(e); }
    finally { setAuditBusy(false); }
  }

  async function exportAuditTrail() {
    if (!tokens || !selected || !canViewAudit) return;
    setAuditExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams();
    if (auditAction.trim()) params.set("action", auditAction.trim());
    if (auditObjectType.trim()) params.set("object_type", auditObjectType.trim());
    if (auditObjectId.trim()) params.set("object_id", auditObjectId.trim());
    if (auditStartDate) params.set("start_date", auditStartDate);
    if (auditEndDate) params.set("end_date", auditEndDate);
    const path = `/tenants/${selected.tenant.id}/accounting/audit-trail/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) {
        const raw = await response.text();
        throw new Error(raw || `Export failed (${response.status})`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "accounting-audit-trail.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice("Filtered audit trail CSV export downloaded.");
    } catch (e) { reportError(e); }
    finally { setAuditExportBusy(false); }
  }

  function clearAuditFilters() {
    setAuditAction(""); setAuditObjectType(""); setAuditObjectId("");
    setAuditStartDate(""); setAuditEndDate("");
    setAuditEvents([]); setAuditCount(0); setAuditOffset(0);
  }

  async function loadFinancialReports(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokens || !selected) return;
    if (reportStartDate > reportEndDate) {
      setError("Report start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setReportsBusy(true); setError(""); setNotice("");
    const base = `/tenants/${selected.tenant.id}/accounting/reports`;
    try {
      const [pnl, balance, cashFlow] = await Promise.all([
        api<ProfitLossReport>(`${base}/profit-and-loss/?start_date=${reportStartDate}&end_date=${reportEndDate}`, tokens.access),
        api<BalanceSheetReport>(`${base}/balance-sheet/?end_date=${reportEndDate}`, tokens.access),
        api<CashFlowReport>(`${base}/cash-flow/?start_date=${reportStartDate}&end_date=${reportEndDate}`, tokens.access),
      ]);
      setProfitLossReport(pnl);
      setBalanceSheetReport(balance);
      setCashFlowReport(cashFlow);
      setNotice("Financial reports refreshed using posted journal entries.");
    } catch (e) { reportError(e); }
    finally { setReportsBusy(false); }
  }


  async function loadCashFlowTrend() {
    if (!tokens || !selected || !reportStartDate || !reportEndDate) return;
    if (reportStartDate > reportEndDate) { setError("Report start date cannot be after the end date."); setNotice(""); return; }
    setCashFlowTrendBusy(true); setError(""); setNotice("");
    try {
      const result = await api<CashFlowTrend>(
        `/tenants/${selected.tenant.id}/accounting/reports/cash-flow-trend/?start_date=${reportStartDate}&end_date=${reportEndDate}`,
        tokens.access,
      );
      setCashFlowTrend(result);
      setNotice("Monthly cash flow trend loaded using posted journal entries.");
    } catch (e) { reportError(e); }
    finally { setCashFlowTrendBusy(false); }
  }


  async function exportCashFlowTrend(format: "xlsx" | "pdf") {
    if (!tokens || !selected || !cashFlowTrend || !reportStartDate || !reportEndDate) return;
    setCashFlowTrendExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams({ start_date: reportStartDate, end_date: reportEndDate, export_format: format });
    const path = `/tenants/${selected.tenant.id}/accounting/reports/cash-flow-trend/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) throw new Error(await response.text() || `Monthly cash flow trend ${format.toUpperCase()} export failed`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `monthly-cash-flow-trend.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`Monthly cash flow trend ${format.toUpperCase()} downloaded.`);
    } catch (e) { reportError(e); }
    finally { setCashFlowTrendExportBusy(false); }
  }

  function exportCashFlowTrendCsv() {
    if (!cashFlowTrend) return;
    const headers = ["Month", "Period start", "Period end", "Opening cash/bank", "Operating cash flow", "Investing cash flow", "Financing cash flow", "Unclassified cash flow", "Net change in cash", "Cumulative net cash movement", "Closing cash/bank", "Change vs previous month", "Change vs previous month (%)"];
    const rows = cashFlowTrend.periods.map((period, index) => {
      const current = Number(period.net_change_in_cash) || 0;
      const previous = index > 0 ? Number(cashFlowTrend.periods[index - 1].net_change_in_cash) || 0 : null;
      const variance = previous === null ? "" : (current - previous).toFixed(2);
      const variancePercent = previous === null || previous === 0 ? "" : (((current - previous) / Math.abs(previous)) * 100).toFixed(2);
      const cumulative = cashFlowTrend.periods.slice(0, index + 1)
        .reduce((sum, item) => sum + Math.round((Number(item.net_change_in_cash) || 0) * 100), 0) / 100;
      return [
        period.label, period.start_date, period.end_date, period.opening_cash_and_bank,
        period.operating_cash_flow, period.investing_cash_flow, period.financing_cash_flow,
        period.unclassified_cash_flow, period.net_change_in_cash, cumulative.toFixed(2),
        period.closing_cash_and_bank, variance, variancePercent,
      ];
    });
    const cell = (value: unknown, protectFormula = false) => {
      let text = String(value ?? "");
      if (protectFormula && /^[\\s]*[=+@-]/.test(text)) text = "'" + text;
      return '"' + text.replace(/"/g, '""') + '"';
    };
    const csv = [headers, ...rows].map((row) => row.map((value, index) => cell(value, index < 3)).join(",")).join("\\r\\n");
    const blob = new Blob(["\\uFEFF", csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "monthly-cash-flow-trend.csv";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
    setNotice("Monthly cash flow trend CSV downloaded with month-over-month movement analysis.");
    setError("");
  }

  async function loadComparativeProfitLoss() {
    if (!tokens || !selected) return;
    if (!reportStartDate || !reportEndDate || reportStartDate > reportEndDate) {
      setError("Select a valid reporting date range before comparing periods.");
      setNotice("");
      return;
    }
    setComparativeBusy(true); setError(""); setNotice("");
    try {
      const result = await api<ComparativeProfitLoss>(
        `/tenants/${selected.tenant.id}/accounting/reports/comparative-profit-and-loss/?start_date=${reportStartDate}&end_date=${reportEndDate}`,
        tokens.access,
      );
      setComparativeProfitLoss(result);
      setNotice("Comparative Profit & Loss loaded. The comparison uses the immediately preceding equal-length period.");
    } catch (e) { reportError(e); }
    finally { setComparativeBusy(false); }
  }

  async function loadComparativeBalanceSheet() {
    if (!tokens || !selected || !reportEndDate) return;
    setComparativeBalanceBusy(true); setError(""); setNotice("");
    try {
      const result = await api<ComparativeBalanceSheet>(
        `/tenants/${selected.tenant.id}/accounting/reports/comparative-balance-sheet/?as_of_date=${reportEndDate}`,
        tokens.access,
      );
      setComparativeBalanceSheet(result);
      setNotice("Comparative Balance Sheet loaded against the same date one year earlier.");
    } catch (e) { reportError(e); }
    finally { setComparativeBalanceBusy(false); }
  }

  async function loadComparativeTrialBalance() {
    if (!tokens || !selected || !reportStartDate || !reportEndDate) return;
    if (reportStartDate > reportEndDate) { setError("Report start date cannot be after the end date."); setNotice(""); return; }
    setComparativeTrialBalanceBusy(true); setError(""); setNotice("");
    try {
      const result = await api<ComparativeTrialBalance>(
        `/tenants/${selected.tenant.id}/accounting/reports/comparative-trial-balance/?start_date=${reportStartDate}&end_date=${reportEndDate}`,
        tokens.access,
      );
      setComparativeTrialBalance(result);
      setNotice("Comparative Trial Balance loaded against the day before the selected period.");
    } catch (e) { reportError(e); }
    finally { setComparativeTrialBalanceBusy(false); }
  }

  async function exportFinancialKpiRatios(format: "xlsx" | "pdf") {
    if (!tokens || !selected || !financialKpis || !reportStartDate || !reportEndDate) return;
    const params = new URLSearchParams({ start_date: reportStartDate, end_date: reportEndDate, export_format: format });
    const path = `/tenants/${selected.tenant.id}/accounting/reports/financial-kpi-ratios/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) throw new Error(await response.text() || `Financial KPI ${format.toUpperCase()} export failed`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `financial-kpi-ratios.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`Financial KPI ratios ${format.toUpperCase()} downloaded.`);
    } catch (e) { reportError(e); }
  }

  async function exportComparativeFinancialReports(format: "xlsx" | "pdf") {
    if (!tokens || !selected || !reportStartDate || !reportEndDate) return;
    if (reportStartDate > reportEndDate) { setError("Report start date cannot be after the end date."); setNotice(""); return; }
    setError(""); setNotice("");
    const params = new URLSearchParams({ start_date: reportStartDate, end_date: reportEndDate, export_format: format });
    const path = `/tenants/${selected.tenant.id}/accounting/reports/comparative-financial-reports/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) throw new Error(await response.text() || `Comparative reports ${format.toUpperCase()} export failed`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `comparative-financial-reports.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`Comparative financial reports ${format.toUpperCase()} downloaded.`);
    } catch (e) { reportError(e); }
  }

  async function exportComparativeTrialBalance(format: "xlsx" | "pdf") {
    if (!tokens || !selected || !comparativeTrialBalance || !reportStartDate || !reportEndDate) return;
    setComparativeTrialBalanceExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams({ start_date: reportStartDate, end_date: reportEndDate, export_format: format });
    const path = `/tenants/${selected.tenant.id}/accounting/reports/comparative-trial-balance/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) throw new Error(await response.text() || `Comparative Trial Balance ${format.toUpperCase()} export failed`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `comparative-trial-balance.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`Comparative Trial Balance ${format.toUpperCase()} downloaded.`);
    } catch (e) { reportError(e); }
    finally { setComparativeTrialBalanceExportBusy(false); }
  }

  async function loadComparativeCashFlow() {
    if (!tokens || !selected || !reportStartDate || !reportEndDate) return;
    if (reportStartDate > reportEndDate) { setError('Report start date cannot be after the end date.'); setNotice(''); return; }
    setComparativeCashFlowBusy(true); setError(''); setNotice('');
    try {
      const result = await api<ComparativeCashFlow>(
        `/tenants/${selected.tenant.id}/accounting/reports/comparative-cash-flow/?start_date=${reportStartDate}&end_date=${reportEndDate}`,
        tokens.access,
      );
      setComparativeCashFlow(result);
      setNotice('Comparative Cash Flow loaded against the immediately preceding equal-length period.');
    } catch (e) { reportError(e); }
    finally { setComparativeCashFlowBusy(false); }
  }
  async function loadAllComparativeFinancialReports() {
    if (!tokens || !selected || !reportStartDate || !reportEndDate) return;
    if (reportStartDate > reportEndDate) {
      setError("Report start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setComparativeReportsBusy(true); setError(""); setNotice("");
    const base = `/tenants/${selected.tenant.id}/accounting/reports`;
    try {
      const [profitLoss, balanceSheet, cashFlow] = await Promise.all([
        api<ComparativeProfitLoss>(`${base}/comparative-profit-and-loss/?start_date=${reportStartDate}&end_date=${reportEndDate}`, tokens.access),
        api<ComparativeBalanceSheet>(`${base}/comparative-balance-sheet/?as_of_date=${reportEndDate}`, tokens.access),
        api<ComparativeCashFlow>(`${base}/comparative-cash-flow/?start_date=${reportStartDate}&end_date=${reportEndDate}`, tokens.access),
      ]);
      setComparativeProfitLoss(profitLoss);
      setComparativeBalanceSheet(balanceSheet);
      setComparativeCashFlow(cashFlow);
      setNotice("All comparative financial reports loaded. P&L and Cash Flow use the preceding equal-length period; Balance Sheet uses the same date one year earlier.");
    } catch (e) { reportError(e); }
    finally { setComparativeReportsBusy(false); }
  }


  async function loadFinancialKpis() {
    if (!tokens || !selected || !reportStartDate || !reportEndDate) return;
    if (reportStartDate > reportEndDate) {
      setError("Report start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setFinancialKpisBusy(true); setError(""); setNotice("");
    try {
      const params = new URLSearchParams({ start_date: reportStartDate, end_date: reportEndDate });
      const result = await api<FinancialKpiRatios>(
        `/tenants/${selected.tenant.id}/accounting/reports/financial-kpi-ratios/?${params.toString()}`,
        tokens.access,
      );
      setFinancialKpis(result);
      setNotice("Financial KPI dashboard refreshed using posted journal entries.");
    } catch (e) { reportError(e); }
    finally { setFinancialKpisBusy(false); }
  }

  async function loadFinancialKpiTrend() {
    if (!tokens || !selected || !reportStartDate || !reportEndDate) return;
    if (reportStartDate > reportEndDate) { setError("Report start date cannot be after the end date."); setNotice(""); return; }
    setFinancialKpiTrendBusy(true); setError(""); setNotice("");
    try {
      const params = new URLSearchParams({ start_date: reportStartDate, end_date: reportEndDate });
      const result = await api<FinancialKpiTrend>(`/tenants/${selected.tenant.id}/accounting/reports/financial-kpi-trend/?${params.toString()}`, tokens.access);
      setFinancialKpiTrend(result);
      setNotice("Monthly financial KPI trend loaded.");
    } catch (e) { reportError(e); }
    finally { setFinancialKpiTrendBusy(false); }
  }


  async function exportFinancialKpiTrend(format: "xlsx" | "pdf") {
    if (!tokens || !selected || !financialKpiTrend || !reportStartDate || !reportEndDate) return;
    setFinancialKpiTrendExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams({ start_date: reportStartDate, end_date: reportEndDate, export_format: format });
    const path = `/tenants/${selected.tenant.id}/accounting/reports/financial-kpi-trend/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) throw new Error(await response.text() || `Monthly KPI trend ${format.toUpperCase()} export failed`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `monthly-financial-kpi-trend.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`Monthly KPI trend ${format.toUpperCase()} downloaded.`);
    } catch (e) { reportError(e); }
    finally { setFinancialKpiTrendExportBusy(false); }
  }

  async function loadComparativeFinancialKpis() {
    if (!tokens || !selected || !reportStartDate || !reportEndDate) return;
    if (reportStartDate > reportEndDate) { setError("Report start date cannot be after the end date."); setNotice(""); return; }
    setComparativeFinancialKpisBusy(true); setError(""); setNotice("");
    try {
      const params = new URLSearchParams({ start_date: reportStartDate, end_date: reportEndDate });
      const result = await api<ComparativeFinancialKpiRatios>(
        `/tenants/${selected.tenant.id}/accounting/reports/comparative-financial-kpi-ratios/?${params.toString()}`,
        tokens.access,
      );
      setComparativeFinancialKpis(result);
      setNotice("Comparative financial KPI ratios loaded.");
    } catch (e) { reportError(e); }
    finally { setComparativeFinancialKpisBusy(false); }
  }

  async function exportFinancialStatements(format: "xlsx" | "pdf") {
    if (!tokens || !selected || !profitLossReport || !balanceSheetReport || !cashFlowReport) return;
    if (reportStartDate > reportEndDate) {
      setError("Report start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setFinancialStatementsExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams({ export_format: format, start_date: reportStartDate, end_date: reportEndDate });
    const path = `/tenants/${selected.tenant.id}/accounting/reports/document-export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) {
        const raw = await response.text();
        throw new Error(raw || `Export failed (${response.status})`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `financial-statements.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`Financial statements ${format.toUpperCase()} export downloaded.`);
    } catch (e) { reportError(e); }
    finally { setFinancialStatementsExportBusy(false); }
  }

  async function loadGeneralLedger(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokens || !selected) return;
    if (generalLedgerStart && generalLedgerEnd && generalLedgerStart > generalLedgerEnd) {
      setError("General Ledger start date cannot be after the end date."); setNotice(""); return;
    }
    setGeneralLedgerBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams();
    if (generalLedgerStart) params.set("start_date", generalLedgerStart);
    if (generalLedgerEnd) params.set("end_date", generalLedgerEnd);
    try {
      const data = await api<GeneralLedger>(`/tenants/${selected.tenant.id}/accounting/general-ledger/?${params.toString()}`, tokens.access);
      setGeneralLedger(data);
      setNotice("General Ledger loaded using posted journal entries only.");
    } catch (e) { reportError(e); }
    finally { setGeneralLedgerBusy(false); }
  }

  async function exportGeneralLedgerCSV() {
    if (!tokens || !selected || !generalLedger) return;
    if (generalLedgerStart && generalLedgerEnd && generalLedgerStart > generalLedgerEnd) {
      setError("General Ledger start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setGeneralLedgerExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams();
    if (generalLedgerStart) params.set("start_date", generalLedgerStart);
    if (generalLedgerEnd) params.set("end_date", generalLedgerEnd);
    const path = `/tenants/${selected.tenant.id}/accounting/general-ledger/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) {
        const raw = await response.text();
        throw new Error(raw || `General Ledger export failed (${response.status})`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "general-ledger.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice("General Ledger CSV downloaded for the selected date range.");
    } catch (e) { reportError(e); }
    finally { setGeneralLedgerExportBusy(false); }
  }

  async function exportGeneralLedgerDocument(format: "xlsx" | "pdf") {
    if (!tokens || !selected || !generalLedger) return;
    if (generalLedgerStart && generalLedgerEnd && generalLedgerStart > generalLedgerEnd) {
      setError("General Ledger start date cannot be after the end date."); setNotice(""); return;
    }
    setGeneralLedgerExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams({ export_format: format });
    if (generalLedgerStart) params.set("start_date", generalLedgerStart);
    if (generalLedgerEnd) params.set("end_date", generalLedgerEnd);
    const path = `/tenants/${selected.tenant.id}/accounting/general-ledger/document-export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) {
        const raw = await response.text();
        throw new Error(raw || `General Ledger ${format.toUpperCase()} export failed (${response.status})`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `general-ledger.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`General Ledger ${format.toUpperCase()} downloaded for the selected date range.`);
    } catch (e) { reportError(e); }
    finally { setGeneralLedgerExportBusy(false); }
  }

  async function loadLedgerAccounts() {
    if (!tokens || !selected) return;
    setLedgerBusy(true); setError(""); setNotice("");
    try {
      const rows = await api<LedgerAccount[]>(`/tenants/${selected.tenant.id}/accounting/accounts/`, tokens.access);
      const active = rows.filter((account) => account.is_active).sort((a, b) => a.code.localeCompare(b.code));
      setLedgerAccounts(active);
      if (!active.length) { setLedgerAccountId(""); setAccountLedger(null); setNotice("No active accounts are available in this workspace."); }
      else {
        const nextId = active.some((account) => String(account.id) === ledgerAccountId) ? ledgerAccountId : String(active[0].id);
        setLedgerAccountId(nextId);
        setNotice("Account list loaded. Select an account and view its ledger.");
      }
    } catch (e) { reportError(e); }
    finally { setLedgerBusy(false); }
  }

  async function viewAccountLedger(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokens || !selected || !ledgerAccountId) return;
    if (ledgerStartDate && ledgerEndDate && ledgerStartDate > ledgerEndDate) {
      setError("Ledger start date cannot be after the end date."); setNotice(""); return;
    }
    setLedgerBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams();
    if (ledgerStartDate) params.set("start_date", ledgerStartDate);
    if (ledgerEndDate) params.set("end_date", ledgerEndDate);
    try {
      const data = await api<AccountLedger>(`/tenants/${selected.tenant.id}/accounting/accounts/${ledgerAccountId}/ledger/?${params.toString()}`, tokens.access);
      setAccountLedger(data);
      setNotice("Account ledger loaded. Balances include posted journal entries only.");
    } catch (e) { reportError(e); }
    finally { setLedgerBusy(false); }
  }

  async function exportAccountLedgerCSV() {
    if (!tokens || !selected || !accountLedger || !ledgerAccountId) return;
    if (ledgerStartDate && ledgerEndDate && ledgerStartDate > ledgerEndDate) {
      setError("Ledger start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setAccountLedgerExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams();
    if (ledgerStartDate) params.set("start_date", ledgerStartDate);
    if (ledgerEndDate) params.set("end_date", ledgerEndDate);
    const path = `/tenants/${selected.tenant.id}/accounting/accounts/${ledgerAccountId}/ledger/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) {
        const raw = await response.text();
        throw new Error(raw || `Account Ledger export failed (${response.status})`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "account-ledger.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice("Account Ledger CSV downloaded for the selected account and date range.");
    } catch (e) { reportError(e); }
    finally { setAccountLedgerExportBusy(false); }
  }

  async function exportAccountLedgerDocument(format: "xlsx" | "pdf") {
    if (!tokens || !selected || !accountLedger || !ledgerAccountId) return;
    if (ledgerStartDate && ledgerEndDate && ledgerStartDate > ledgerEndDate) {
      setError("Ledger start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setAccountLedgerExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams({ export_format: format });
    if (ledgerStartDate) params.set("start_date", ledgerStartDate);
    if (ledgerEndDate) params.set("end_date", ledgerEndDate);
    const path = `/tenants/${selected.tenant.id}/accounting/accounts/${ledgerAccountId}/ledger/document-export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) {
        const raw = await response.text();
        throw new Error(raw || `Account Ledger ${format.toUpperCase()} export failed (${response.status})`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `account-ledger.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`Account Ledger ${format.toUpperCase()} downloaded for the selected account and date range.`);
    } catch (e) { reportError(e); }
    finally { setAccountLedgerExportBusy(false); }
  }

  async function loadTrialBalanceMovement() {
    if (!tokens || !selected || !trialBalanceStartDate || !trialBalanceEndDate) return;
    if (trialBalanceStartDate > trialBalanceEndDate) { setError('Trial Balance start date cannot be after the end date.'); setNotice(''); return; }
    setTrialBalanceMovementBusy(true); setError(''); setNotice('');
    try {
      const params = new URLSearchParams({ start_date: trialBalanceStartDate, end_date: trialBalanceEndDate });
      const result = await api<TrialBalanceMovement>(`/tenants/${selected.tenant.id}/accounting/reports/trial-balance-movement/?${params.toString()}`, tokens.access);
      setTrialBalanceMovement(result);
      setNotice('Trial Balance movement report loaded.');
    } catch (e) { reportError(e); }
    finally { setTrialBalanceMovementBusy(false); }
  }
  async function exportTrialBalanceMovement(format: "xlsx" | "pdf") {
    if (!tokens || !selected || !trialBalanceStartDate || !trialBalanceEndDate) return;
    if (trialBalanceStartDate > trialBalanceEndDate) {
      setError("Trial Balance start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setTrialBalanceMovementExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams({ start_date: trialBalanceStartDate, end_date: trialBalanceEndDate, export_format: format });
    const path = `/tenants/${selected.tenant.id}/accounting/reports/trial-balance-movement/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) throw new Error(await response.text() || `Trial Balance Movement ${format.toUpperCase()} export failed`);
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `trial-balance-movement.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`Trial Balance Movement ${format.toUpperCase()} downloaded.`);
    } catch (e) { reportError(e); }
    finally { setTrialBalanceMovementExportBusy(false); }
  }

  async function exportTrialBalance(format: "xlsx" | "pdf") {
    if (!tokens || !selected) return;
    if (trialBalanceStartDate && trialBalanceEndDate && trialBalanceStartDate > trialBalanceEndDate) {
      setError("Trial Balance start date cannot be after the end date.");
      setNotice("");
      return;
    }
    setTrialBalanceExportBusy(true); setError(""); setNotice("");
    const params = new URLSearchParams({ export_format: format });
    if (trialBalanceStartDate) params.set("start_date", trialBalanceStartDate);
    if (trialBalanceEndDate) params.set("end_date", trialBalanceEndDate);
    const path = `/tenants/${selected.tenant.id}/accounting/trial-balance/export/?${params.toString()}`;
    try {
      const send = (access: string) => fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${access}` } });
      let response = await send(tokens.access);
      if (response.status === 401) {
        const refreshed = await refreshAccessToken();
        if (refreshed) response = await send(refreshed);
      }
      if (!response.ok) {
        const raw = await response.text();
        throw new Error(raw || `Trial Balance export failed (${response.status})`);
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `trial-balance.${format}`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setNotice(`Trial Balance ${format.toUpperCase()} downloaded for the selected date range.`);
    } catch (e) { reportError(e); }
    finally { setTrialBalanceExportBusy(false); }
  }

  function logout() {
    sessionStorage.removeItem("fbr-smart-tax-tokens");
    setTokens(null);
    setMemberships([]);
    setMembers([]);
    setInvitations([]);
    setSelectedId("");
  }

  async function handleAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setError(""); setNotice("");
    try {
      if (isRegister) {
        await api("/auth/register/", undefined, {
          method: "POST",
          body: JSON.stringify({ username, email, phone_number: phone, password }),
        });
      }
      const result = await api<Tokens>("/auth/token/", undefined, {
        method: "POST", body: JSON.stringify({ email, password }),
      });
      sessionStorage.setItem("fbr-smart-tax-tokens", JSON.stringify(result));
      setTokens(result);
      setNotice(isRegister ? "Account created. You are now signed in." : "Welcome back.");
      setPassword("");
    } catch (e) { reportError(e); }
    finally { setBusy(false); }
  }

  async function createTenant(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokens) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api<Tenant>("/tenants/register/", tokens.access, {
        method: "POST",
        body: JSON.stringify({ name: tenantName, slug: tenantSlug, legal_name: legalName, tax_registration_number: taxNumber }),
      });
      await loadTenants(tokens.access);
      setTenantName(""); setTenantSlug(""); setLegalName(""); setTaxNumber("");
      setNotice("Business workspace created.");
    } catch (e) { reportError(e); }
    finally { setBusy(false); }
  }

  async function sendInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokens || !selected) return;
    setBusy(true); setError(""); setNotice("");
    try {
      await api(`/tenants/${selected.tenant.id}/invitations/`, tokens.access, {
        method: "POST", body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
      });
      setInviteEmail("");
      await loadWorkspace(tokens.access, selected.tenant.id);
      setNotice("Invitation email sent.");
    } catch (e) { reportError(e); }
    finally { setBusy(false); }
  }

  async function updateMember(member: Member, changes: Partial<Pick<Member, "role" | "is_active">>) {
    if (!tokens || !selected) return;
    setError(""); setNotice("");
    try {
      await api(`/tenants/${selected.tenant.id}/members/${member.id}/`, tokens.access, {
        method: "PATCH", body: JSON.stringify(changes),
      });
      await loadWorkspace(tokens.access, selected.tenant.id);
      setNotice("Member updated.");
    } catch (e) { reportError(e); }
  }

  async function acceptInvitation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!tokens) { setError("Please sign in using the email address that received this invitation."); return; }
    setBusy(true); setError(""); setNotice("");
    try {
      await api("/tenants/invitations/accept/", tokens.access, {
        method: "POST", body: JSON.stringify({ token: inviteToken }),
      });
      window.history.replaceState({}, "", window.location.pathname);
      setInviteToken("");
      await loadTenants(tokens.access);
      setNotice("Invitation accepted. The business workspace is now available.");
    } catch (e) { reportError(e); }
    finally { setBusy(false); }
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <a className="brand" href="#"><span className="brand-mark">ST</span><span>FBR Smart Tax<small>by OraSoft Technologies</small></span></a>
        {tokens && <button className="button button-ghost" onClick={logout}>Sign out</button>}
      </header>

      <section className="hero">
        <div><p className="eyebrow">BUSINESS MANAGEMENT PLATFORM</p><h1>One workspace.<br /><span>Clear control.</span></h1><p className="hero-copy">Manage your business team, access roles and invitations from one secure dashboard.</p></div>
        <div className="hero-art" aria-hidden="true"><div className="orb orb-one" /><div className="orb orb-two" /><div className="art-card"><span>WORKSPACE</span><strong>ERP</strong><small>ACCOUNTING · TAX · TEAM</small></div></div>
      </section>

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert alert-success" role="status">{notice}</div>}

      {!tokens ? (
        <section className="panel auth-panel">
          <div className="panel-heading"><div><p className="eyebrow">GET STARTED</p><h2>{isRegister ? "Create your account" : "Sign in to your account"}</h2></div><span className="step-chip">SECURE ACCESS</span></div>
          <form onSubmit={handleAuth} className="form-grid">
            {isRegister && <label>Username<input required value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" /></label>}
            <label>Email address<input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
            {isRegister && <label>Phone number<input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+92..." /></label>}
            <label>Password<input required type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={isRegister ? "new-password" : "current-password"} /></label>
            <button className="button button-primary full-width" disabled={busy}>{busy ? "Please wait…" : isRegister ? "Create account" : "Sign in"}</button>
          </form>
          <p className="switch-auth">{isRegister ? "Already registered?" : "New to FBR Smart Tax?"} <button className="text-button" onClick={() => setIsRegister(!isRegister)}>{isRegister ? "Sign in" : "Create an account"}</button></p>
          {inviteToken && <p className="hint">An invitation link was detected. Sign in with the invited email, then accept it below.</p>}
        </section>
      ) : (
        <div className="dashboard">
          {inviteToken && <section className="panel invite-accept"><div className="panel-heading"><div><p className="eyebrow">TEAM INVITATION</p><h2>Accept your invitation</h2></div></div><form onSubmit={acceptInvitation} className="inline-form"><input aria-label="Invitation token" value={inviteToken} onChange={(e) => setInviteToken(e.target.value)} required /><button className="button button-primary" disabled={busy}>Accept invitation</button></form><p className="muted">Make sure you are signed in with the email address that received the invitation.</p></section>}

          <section className="workspace-head">
            <div><p className="eyebrow">YOUR ORGANIZATION</p><h2>Workspace dashboard</h2></div>
            <span className="status-pill"><i /> Connected</span>
          </section>

          <section className="panel workspace-panel">
            <div className="panel-heading"><div><p className="eyebrow">ACTIVE WORKSPACE</p><h2>{selected?.tenant.name || "No workspace selected"}</h2></div>{selected && <span className="role-chip">{roleLabels[selected.role]}</span>}</div>
            {memberships.length > 0 ? <label className="workspace-select">Switch workspace<select value={selected?.tenant.id || ""} onChange={(e) => setSelectedId(e.target.value)}>{memberships.map((m) => <option key={m.tenant.id} value={m.tenant.id}>{m.tenant.name} · {roleLabels[m.role]}</option>)}</select></label> : <p className="muted">You do not belong to a workspace yet. Create one below or accept an invitation.</p>}
          </section>


            <section className="panel financial-reports">
            <div className="panel-heading"><div><p className="eyebrow">ACCOUNTING · PHASE 1.28</p><h2>Financial reporting center</h2></div><span className="count-chip">3 reports</span></div>
            <form className="report-filter" onSubmit={loadFinancialReports}>
              <label>Period start<input type="date" required value={reportStartDate} onChange={(e) => { setReportStartDate(e.target.value); setComparativeProfitLoss(null); }} /></label>
              <label>Period end / balance sheet as of<input type="date" required value={reportEndDate} onChange={(e) => { setReportEndDate(e.target.value); setComparativeProfitLoss(null); setComparativeBalanceSheet(null); }} /></label>
              <button className="button button-primary" disabled={reportsBusy || !selected}>{reportsBusy ? "Generating…" : "Generate reports"}</button>
            </form>
            <div className="report-export-actions"><button type="button" className="button button-ghost" disabled={financialStatementsExportBusy || reportsBusy || !profitLossReport || !balanceSheetReport || !cashFlowReport} onClick={() => exportFinancialStatements("xlsx")}>{financialStatementsExportBusy ? "Preparing…" : "Export Excel"}</button><button type="button" className="button button-ghost" disabled={financialStatementsExportBusy || reportsBusy || !profitLossReport || !balanceSheetReport || !cashFlowReport} onClick={() => exportFinancialStatements("pdf")}>Export PDF</button></div>
            <div className="report-export-actions"><button type="button" className="button button-primary" disabled={comparativeReportsBusy || !selected || !reportStartDate || !reportEndDate} onClick={loadAllComparativeFinancialReports}>{comparativeReportsBusy ? "Loading comparisons…" : "Load all comparative financial reports"}</button></div>

            <section className="report-block financial-kpi-dashboard">
              <div className="panel-heading"><div><p className="eyebrow">MANAGEMENT INSIGHTS · PHASE 1.51</p><h3>Financial KPI dashboard</h3></div><span className="count-chip">5 indicators</span></div>
              <p className="muted">Calculate management ratios for the selected reporting period. Values are derived from posted entries in this workspace.</p>
              <div className="report-export-actions"><button type="button" className="button button-primary" disabled={financialKpisBusy || !selected || !reportStartDate || !reportEndDate} onClick={loadFinancialKpis}>{financialKpisBusy ? "Calculating…" : "Calculate financial KPIs"}</button><button type="button" className="button button-ghost" disabled={!financialKpis} onClick={() => exportFinancialKpiRatios("xlsx")}>Export Excel</button><button type="button" className="button button-ghost" disabled={!financialKpis} onClick={() => exportFinancialKpiRatios("pdf")}>Export PDF</button></div>
              {financialKpis && <>
                <p className="muted">Period: {financialKpis.period.start_date} to {financialKpis.period.end_date}</p>
                <div className="report-kpis financial-kpi-cards">
                  <div><small>NET PROFIT MARGIN</small><strong>{financialKpis.metrics.net_profit_margin.value_percent === null ? "N/A" : `${financialKpis.metrics.net_profit_margin.value_percent}%`}</strong><small>{financialKpis.metrics.net_profit_margin.formula}</small></div>
                  <div><small>EXPENSE TO INCOME</small><strong>{financialKpis.metrics.expense_to_income.value_percent === null ? "N/A" : `${financialKpis.metrics.expense_to_income.value_percent}%`}</strong><small>{financialKpis.metrics.expense_to_income.formula}</small></div>
                  <div><small>LIABILITIES TO ASSETS</small><strong>{financialKpis.metrics.liabilities_to_assets.value_percent === null ? "N/A" : `${financialKpis.metrics.liabilities_to_assets.value_percent}%`}</strong><small>{financialKpis.metrics.liabilities_to_assets.formula}</small></div>
                  <div><small>EQUITY TO ASSETS</small><strong>{financialKpis.metrics.equity_to_assets.value_percent === null ? "N/A" : `${financialKpis.metrics.equity_to_assets.value_percent}%`}</strong><small>{financialKpis.metrics.equity_to_assets.formula}</small></div>
                  <div><small>RETURN ON AVERAGE ASSETS</small><strong>{financialKpis.metrics.return_on_average_assets.value_percent === null ? "N/A" : `${financialKpis.metrics.return_on_average_assets.value_percent}%`}</strong><small>{financialKpis.metrics.return_on_average_assets.formula}</small></div>
                </div>
                <div className="table-wrap"><table><thead><tr><th>Indicator</th><th>Numerator</th><th>Denominator</th><th>Result</th></tr></thead><tbody>
                  {([
                    ["Net profit margin", financialKpis.metrics.net_profit_margin],
                    ["Expense to income", financialKpis.metrics.expense_to_income],
                    ["Liabilities to assets", financialKpis.metrics.liabilities_to_assets],
                    ["Equity to assets", financialKpis.metrics.equity_to_assets],
                    ["Return on average assets", financialKpis.metrics.return_on_average_assets],
                  ] as [string, FinancialKpiMetric][]).map(([label, metric]) => <tr key={label}><td>{label}<small>{metric.formula}</small></td><td>{metric.numerator}</td><td>{metric.denominator}</td><td>{metric.value_percent === null ? "N/A" : `${metric.value_percent}%`}</td></tr>)}
                </tbody></table></div>
                <p className="muted">Income: {financialKpis.totals.income} · Expenses: {financialKpis.totals.expenses} · Net profit: {financialKpis.totals.net_profit} · Closing assets: {financialKpis.totals.closing_assets}</p>
                {financialKpis.notes.map((note) => <p className="muted" key={note}>{note}</p>)}
              </>}
              <div className="report-export-actions"><button type="button" className="button button-ghost" disabled={financialKpiTrendBusy || !selected || !reportStartDate || !reportEndDate} onClick={loadFinancialKpiTrend}>{financialKpiTrendBusy ? "Loading monthly trend…" : "Load monthly KPI trend"}</button></div>
              {financialKpiTrend && <div className="report-block"><h4>Monthly KPI trend <small>{financialKpiTrend.start_date} to {financialKpiTrend.end_date}</small></h4><div className="report-export-actions"><button type="button" className="button button-ghost" disabled={financialKpiTrendExportBusy} onClick={() => exportFinancialKpiTrend("xlsx")}>{financialKpiTrendExportBusy ? "Exporting…" : "Export Excel"}</button><button type="button" className="button button-ghost" disabled={financialKpiTrendExportBusy} onClick={() => exportFinancialKpiTrend("pdf")}>Export PDF</button></div><div className="kpi-trend-chart" role="img" aria-label="Monthly income and expenses comparison chart"><div className="kpi-trend-legend"><span><i className="income-key" />Income</span><span><i className="expense-key" />Expenses</span></div>{financialKpiTrend.periods.map((period) => { const income = Math.max(0, Number(period.income) || 0); const expenses = Math.max(0, Number(period.expenses) || 0); const ceiling = Math.max(1, ...financialKpiTrend.periods.flatMap((point) => [Number(point.income) || 0, Number(point.expenses) || 0])); return <div className="kpi-trend-month" key={period.label}><div className="kpi-trend-bars"><div className="kpi-trend-bar income-bar" style={{ height: `${Math.max(2, income / ceiling * 100)}%` }} title={`Income: ${period.income}`} /><div className="kpi-trend-bar expense-bar" style={{ height: `${Math.max(2, expenses / ceiling * 100)}%` }} title={`Expenses: ${period.expenses}`} /></div><small>{period.label}</small></div>; })}</div><div className="table-wrap"><table><thead><tr><th>Month</th><th>Income</th><th>Expenses</th><th>Net profit</th><th>Net margin %</th><th>Expense / income %</th><th>Liabilities / assets %</th><th>Equity / assets %</th><th>Return on avg. assets %</th></tr></thead><tbody>{financialKpiTrend.periods.map((period) => <tr key={period.label}><td>{period.label}</td><td>{period.income}</td><td>{period.expenses}</td><td>{period.net_profit}</td><td>{period.metrics.net_profit_margin ?? "N/A"}</td><td>{period.metrics.expense_to_income ?? "N/A"}</td><td>{period.metrics.liabilities_to_assets ?? "N/A"}</td><td>{period.metrics.equity_to_assets ?? "N/A"}</td><td>{period.metrics.return_on_average_assets ?? "N/A"}</td></tr>)}</tbody></table></div>{financialKpiTrend.notes.map((note) => <p className="muted" key={note}>{note}</p>)}</div>}
              <div className="report-export-actions"><button type="button" className="button button-ghost" disabled={comparativeFinancialKpisBusy || !selected || !reportStartDate || !reportEndDate} onClick={loadComparativeFinancialKpis}>{comparativeFinancialKpisBusy ? "Comparing KPIs…" : "Compare KPIs with previous period"}</button></div>
              {comparativeFinancialKpis && <div className="report-block"><h4>Comparative Financial KPIs <small>{comparativeFinancialKpis.current_period.start_date} to {comparativeFinancialKpis.current_period.end_date} vs {comparativeFinancialKpis.previous_period.start_date} to {comparativeFinancialKpis.previous_period.end_date}</small></h4><div className="table-wrap"><table><thead><tr><th>Indicator</th><th>Current %</th><th>Previous %</th><th>Variance (pp)</th><th>Variance %</th></tr></thead><tbody>{([
                ["Net profit margin", comparativeFinancialKpis.metrics.net_profit_margin],
                ["Expense to income", comparativeFinancialKpis.metrics.expense_to_income],
                ["Liabilities to assets", comparativeFinancialKpis.metrics.liabilities_to_assets],
                ["Equity to assets", comparativeFinancialKpis.metrics.equity_to_assets],
                ["Return on average assets", comparativeFinancialKpis.metrics.return_on_average_assets],
              ] as [string, ComparativeMetric & { formula: string }][]).map(([label, metric]) => <tr key={label}><td>{label}<small>{metric.formula}</small></td><td>{metric.current === null ? "N/A" : metric.current}</td><td>{metric.previous === null ? "N/A" : metric.previous}</td><td>{metric.variance === null ? "—" : metric.variance}</td><td>{metric.variance_percent === null ? "—" : metric.variance_percent + "%"}</td></tr>)}</tbody></table></div><p className="muted">{comparativeFinancialKpis.percentage_note}</p></div>}
            </section>
            <div className="report-export-actions"><button type="button" className="button button-ghost" disabled={comparativeBusy || !selected} onClick={loadComparativeProfitLoss}>{comparativeBusy ? "Comparing…" : "Compare with previous period"}</button></div>
            {comparativeProfitLoss && <div className="report-block"><h3>Comparative Profit &amp; Loss <small>{comparativeProfitLoss.current_period.start_date} to {comparativeProfitLoss.current_period.end_date} vs {comparativeProfitLoss.previous_period.start_date} to {comparativeProfitLoss.previous_period.end_date}</small></h3><div className="table-wrap"><table><thead><tr><th>Measure</th><th>Current</th><th>Previous</th><th>Variance</th><th>Variance %</th></tr></thead><tbody>{([{label:"Income",metric:comparativeProfitLoss.income},{label:"Expenses",metric:comparativeProfitLoss.expenses},{label:"Net profit",metric:comparativeProfitLoss.net_profit}]).map(({label,metric}) => <tr key={label}><td>{label}</td><td>{metric.current}</td><td>{metric.previous}</td><td>{metric.variance}</td><td>{metric.variance_percent === null ? "—" : `${metric.variance_percent}%`}</td></tr>)}</tbody></table></div><h4>Account-level comparison</h4><div className="table-wrap"><table><thead><tr><th>Account</th><th>Type</th><th>Current</th><th>Previous</th><th>Variance</th><th>Variance %</th></tr></thead><tbody>{comparativeProfitLoss.accounts.map(row => <tr key={row.account_id}><td>{row.code} · {row.name}</td><td>{row.category}</td><td>{row.current}</td><td>{row.previous}</td><td>{row.variance}</td><td>{row.variance_percent === null ? "—" : `${row.variance_percent}%`}</td></tr>)}</tbody></table></div><p className="muted">{comparativeProfitLoss.percentage_note} Only posted journal entries are included.</p></div>}
            <div className="report-export-actions"><button type="button" className="button button-ghost" disabled={comparativeBalanceBusy || !selected || !reportEndDate} onClick={loadComparativeBalanceSheet}>{comparativeBalanceBusy ? "Comparing…" : "Compare Balance Sheet year over year"}</button></div>
            {comparativeBalanceSheet && <div className="report-block"><h3>Comparative Balance Sheet <small>{comparativeBalanceSheet.current_as_of_date} vs {comparativeBalanceSheet.previous_as_of_date}</small></h3><div className="table-wrap"><table><thead><tr><th>Category</th><th>Current</th><th>Previous year</th><th>Variance</th><th>Variance %</th></tr></thead><tbody>{([{label:"Assets",metric:comparativeBalanceSheet.assets},{label:"Liabilities",metric:comparativeBalanceSheet.liabilities},{label:"Equity",metric:comparativeBalanceSheet.equity}]).map(({label,metric}) => <tr key={label}><td>{label}</td><td>{metric.current}</td><td>{metric.previous}</td><td>{metric.variance}</td><td>{metric.variance_percent === null ? "—" : `${metric.variance_percent}%`}</td></tr>)}</tbody></table></div><h4>Account-level comparison</h4><div className="table-wrap"><table><thead><tr><th>Account</th><th>Type</th><th>Current</th><th>Previous year</th><th>Variance</th><th>Variance %</th></tr></thead><tbody>{comparativeBalanceSheet.accounts.map(row => <tr key={row.account_id}><td>{row.code} · {row.name}</td><td>{row.category}</td><td>{row.current}</td><td>{row.previous}</td><td>{row.variance}</td><td>{row.variance_percent === null ? "—" : `${row.variance_percent}%`}</td></tr>)}</tbody></table></div><p className="muted">{comparativeBalanceSheet.percentage_note} Only posted journal entries are included.</p></div>}
            <div className="report-export-actions"><button type="button" className="button button-ghost" disabled={comparativeTrialBalanceBusy || !selected || !reportStartDate || !reportEndDate} onClick={loadComparativeTrialBalance}>{comparativeTrialBalanceBusy ? "Comparing…" : "Compare Trial Balance with prior period"}</button></div>
            {comparativeTrialBalance && <div className="report-block"><h3>Comparative Trial Balance <small>{comparativeTrialBalance.current_as_of_date} vs {comparativeTrialBalance.previous_as_of_date}</small></h3><div className="report-export-actions"><button type="button" className="button button-ghost" disabled={comparativeTrialBalanceExportBusy} onClick={() => exportComparativeTrialBalance("xlsx")}>{comparativeTrialBalanceExportBusy ? "Exporting…" : "Export Excel"}</button><button type="button" className="button button-ghost" disabled={comparativeTrialBalanceExportBusy} onClick={() => exportComparativeTrialBalance("pdf")}>Export PDF</button></div><div className="report-kpis"><div><small>Current debit / credit</small><strong>{comparativeTrialBalance.current_totals.debit} / {comparativeTrialBalance.current_totals.credit}</strong><span>{comparativeTrialBalance.current_totals.is_balanced ? "Balanced" : "Out of balance"}</span></div><div><small>Previous debit / credit</small><strong>{comparativeTrialBalance.previous_totals.debit} / {comparativeTrialBalance.previous_totals.credit}</strong><span>{comparativeTrialBalance.previous_totals.is_balanced ? "Balanced" : "Out of balance"}</span></div></div><div className="table-wrap"><table><thead><tr><th>Account</th><th>Type</th><th>Current balance</th><th>Previous balance</th><th>Variance</th><th>Variance %</th></tr></thead><tbody>{comparativeTrialBalance.accounts.map(row => <tr key={row.account_id}><td>{row.code} · {row.name}</td><td>{row.category}</td><td>{row.current}</td><td>{row.previous}</td><td>{row.variance}</td><td>{row.variance_percent === null ? "—" : `${row.variance_percent}%`}</td></tr>)}</tbody></table></div><p className="muted">{comparativeTrialBalance.percentage_note} Positive balances are debit-normal; negative balances are credit-normal. Posted journal entries only.</p></div>}
            <div className="report-export-actions"><button type="button" className="button button-ghost" disabled={comparativeCashFlowBusy || !selected || !reportStartDate || !reportEndDate} onClick={loadComparativeCashFlow}>{comparativeCashFlowBusy ? "Comparing…" : "Compare Cash Flow with previous period"}</button></div>
            {comparativeCashFlow && <div className="report-block"><h3>Comparative Cash Flow <small>{comparativeCashFlow.current_period.start_date} to {comparativeCashFlow.current_period.end_date} vs {comparativeCashFlow.previous_period.start_date} to {comparativeCashFlow.previous_period.end_date}</small></h3><div className="table-wrap"><table><thead><tr><th>Metric</th><th>Current</th><th>Previous</th><th>Variance</th><th>Variance %</th></tr></thead><tbody>{([{key:"opening_cash_and_bank",label:"Opening cash and bank"},{key:"operating_cash_flow",label:"Operating cash flow"},{key:"investing_cash_flow",label:"Investing cash flow"},{key:"financing_cash_flow",label:"Financing cash flow"},{key:"unclassified_cash_flow",label:"Unclassified cash flow"},{key:"net_change_in_cash",label:"Net change in cash"},{key:"closing_cash_and_bank",label:"Closing cash and bank"}] as const).map(({key,label}) => { const metric = comparativeCashFlow.metrics[key]; return <tr key={key}><td>{label}</td><td>{metric.current}</td><td>{metric.previous}</td><td>{metric.variance}</td><td>{metric.variance_percent === null ? "—" : `${metric.variance_percent}%`}</td></tr>; })}</tbody></table></div><p className="muted">{comparativeCashFlow.percentage_note} {comparativeCashFlow.classification_note} Only posted journal entries are included.</p></div>}
            <div className="report-export-actions"><button type="button" className="button button-ghost" disabled={!selected || !reportStartDate || !reportEndDate} onClick={() => exportComparativeFinancialReports("xlsx")}>Export Comparative Reports Excel</button><button type="button" className="button button-ghost" disabled={!selected || !reportStartDate || !reportEndDate} onClick={() => exportComparativeFinancialReports("pdf")}>Export Comparative Reports PDF</button></div>
            {!profitLossReport && !balanceSheetReport && !cashFlowReport ? <p className="empty-state">Choose a reporting period and generate the Profit & Loss, Balance Sheet, and Cash Flow reports. Reports include posted journal entries only.</p> : <>
              {profitLossReport && <div className="report-block"><h3>Profit & Loss</h3><div className="report-kpis"><div><small>Total income</small><strong>{profitLossReport.total_income}</strong></div><div><small>Total expenses</small><strong>{profitLossReport.total_expenses}</strong></div><div><small>Net profit</small><strong>{profitLossReport.net_profit}</strong></div></div><div className="report-columns"><div><h4>Income accounts</h4>{profitLossReport.income.length ? profitLossReport.income.map((row) => <p key={row.code}><span>{row.code} · {row.name}</span><strong>{row.amount}</strong></p>) : <p className="muted">No income activity.</p>}</div><div><h4>Expense accounts</h4>{profitLossReport.expenses.length ? profitLossReport.expenses.map((row) => <p key={row.code}><span>{row.code} · {row.name}</span><strong>{row.amount}</strong></p>) : <p className="muted">No expense activity.</p>}</div></div></div>}
              {balanceSheetReport && <div className="report-block"><h3>Balance Sheet <small>As of {reportEndDate}</small></h3><div className="report-kpis"><div><small>Total assets</small><strong>{balanceSheetReport.total_assets}</strong></div><div><small>Liabilities</small><strong>{balanceSheetReport.total_liabilities}</strong></div><div><small>Equity + earnings</small><strong>{balanceSheetReport.total_liabilities_and_equity}</strong></div></div><p><span className={balanceSheetReport.is_balanced ? "member-status active" : "member-status inactive"}>{balanceSheetReport.is_balanced ? "Balanced" : "Out of balance"}</span></p></div>}
              {cashFlowReport && <div className="report-block"><h3>Cash Flow</h3><div className="report-kpis"><div><small>Opening cash / bank</small><strong>{cashFlowReport.opening_cash_and_bank}</strong></div><div><small>Net change</small><strong>{cashFlowReport.net_change_in_cash}</strong></div><div><small>Closing cash / bank</small><strong>{cashFlowReport.closing_cash_and_bank}</strong></div></div><div className="report-export-actions"><button type="button" className="button button-ghost" disabled={cashFlowTrendBusy || !selected || !reportStartDate || !reportEndDate} onClick={loadCashFlowTrend}>{cashFlowTrendBusy ? "Loading monthly cash flow…" : "Load monthly cash flow trend"}</button></div>{cashFlowTrend && <div className="report-block"><h4>Monthly cash flow trend <small>{cashFlowTrend.start_date} to {cashFlowTrend.end_date}</small></h4><div className="report-export-actions"><button type="button" className="button button-ghost" disabled={cashFlowTrendExportBusy} onClick={() => exportCashFlowTrend("xlsx")}>{cashFlowTrendExportBusy ? "Exporting…" : "Export Excel"}</button><button type="button" className="button button-ghost" disabled={cashFlowTrendExportBusy} onClick={() => exportCashFlowTrend("pdf")}>Export PDF</button><button type="button" className="button button-ghost" onClick={exportCashFlowTrendCsv}>Export CSV</button></div><div className="report-kpis cash-flow-trend-summary"><div><small>Operating total</small><strong>{cashFlowTrend.periods.reduce((sum, period) => sum + Number(period.operating_cash_flow), 0).toFixed(2)}</strong></div><div><small>Investing total</small><strong>{cashFlowTrend.periods.reduce((sum, period) => sum + Number(period.investing_cash_flow), 0).toFixed(2)}</strong></div><div><small>Financing total</small><strong>{cashFlowTrend.periods.reduce((sum, period) => sum + Number(period.financing_cash_flow), 0).toFixed(2)}</strong></div><div><small>Unclassified total</small><strong>{cashFlowTrend.periods.reduce((sum, period) => sum + Number(period.unclassified_cash_flow), 0).toFixed(2)}</strong></div><div><small>Period net change</small><strong>{cashFlowTrend.periods.reduce((sum, period) => sum + Number(period.net_change_in_cash), 0).toFixed(2)}</strong></div><div><small>Ending cash / bank</small><strong>{cashFlowTrend.periods.length ? cashFlowTrend.periods[cashFlowTrend.periods.length - 1].closing_cash_and_bank : "—"}</strong></div></div><div className="cash-flow-trend-chart" role="img" aria-label="Monthly operating, investing, financing, unclassified and net cash flow chart"><div className="cash-flow-trend-legend"><span><i className="operating-key" />Operating</span><span><i className="investing-key" />Investing</span><span><i className="financing-key" />Financing</span><span><i className="unclassified-key" />Unclassified</span><span><i className="net-change-key" />Net change</span></div>{cashFlowTrend.periods.map((period) => { const values = [{ key: "operating", value: Number(period.operating_cash_flow) || 0 }, { key: "investing", value: Number(period.investing_cash_flow) || 0 }, { key: "financing", value: Number(period.financing_cash_flow) || 0 }, { key: "unclassified", value: Number(period.unclassified_cash_flow) || 0 }, { key: "net-change", value: Number(period.net_change_in_cash) || 0 }]; const scale = Math.max(1, ...cashFlowTrend.periods.flatMap((point) => [Math.abs(Number(point.operating_cash_flow) || 0), Math.abs(Number(point.investing_cash_flow) || 0), Math.abs(Number(point.financing_cash_flow) || 0), Math.abs(Number(point.unclassified_cash_flow) || 0), Math.abs(Number(point.net_change_in_cash) || 0)])); return <div className="cash-flow-trend-month" key={period.label}><div className="cash-flow-trend-bars">{values.map((item) => <div key={item.key} className={`cash-flow-trend-bar ${item.key}-bar ${item.value < 0 ? "negative" : "positive"}`} style={{ height: `${Math.max(item.value === 0 ? 0 : 2, Math.abs(item.value) / scale * 46)}%` }} title={`${item.key.replace("-", " ")}: ${item.value}`} />)}</div><small>{period.label}</small></div>; })}</div><div className="table-wrap"><table><thead><tr><th>Month</th><th>Opening cash</th><th>Operating</th><th>Investing</th><th>Financing</th><th>Unclassified</th><th>Net change</th><th>Cumulative net movement</th><th>Closing cash</th></tr></thead><tbody>{cashFlowTrend.periods.map((period) => <tr key={period.label}><td>{period.label}</td><td>{period.opening_cash_and_bank}</td><td>{period.operating_cash_flow}</td><td>{period.investing_cash_flow}</td><td>{period.financing_cash_flow}</td><td>{period.unclassified_cash_flow}</td><td>{period.net_change_in_cash}</td><td>{(cashFlowTrend.periods.slice(0, cashFlowTrend.periods.indexOf(period) + 1).reduce((sum, item) => sum + Math.round((Number(item.net_change_in_cash) || 0) * 100), 0) / 100).toFixed(2)}</td><td>{period.closing_cash_and_bank}</td></tr>)}</tbody></table></div><h4>Month-over-month net cash movement</h4><div className="table-wrap"><table><thead><tr><th>Month</th><th>Net cash change</th><th>Change vs previous month</th><th>Change %</th></tr></thead><tbody>{cashFlowTrend.periods.map((period, index) => { const current = Number(period.net_change_in_cash) || 0; const previous = index > 0 ? Number(cashFlowTrend.periods[index - 1].net_change_in_cash) || 0 : null; const variance = previous === null ? null : current - previous; const percent = previous === null || previous === 0 ? null : variance! / Math.abs(previous) * 100; return <tr key={`variance-${period.label}`}><td>{period.label}</td><td>{period.net_change_in_cash}</td><td>{variance === null ? "—" : variance.toFixed(2)}</td><td>{percent === null ? "N/A" : `${percent.toFixed(2)}%`}</td></tr>; })}</tbody></table></div><p className="muted">Percentage change is not available for the first month or when the previous month has zero net movement. Otherwise it is calculated against the absolute previous-month movement. {cashFlowTrend.classification_note}</p></div>}<div className="cash-flow-rows"><p><span>Operating</span><strong>{cashFlowReport.operating_cash_flow}</strong></p><p><span>Investing</span><strong>{cashFlowReport.investing_cash_flow}</strong></p><p><span>Financing</span><strong>{cashFlowReport.financing_cash_flow}</strong></p><p><span>Unclassified</span><strong>{cashFlowReport.unclassified_cash_flow}</strong></p></div><p className="muted">{cashFlowReport.classification_note}</p></div>}
              <p className="muted">Management reports only. Cash-flow classification depends on the categories assigned to counterpart GL accounts; unclassified amounts are shown separately.</p>
            </>}
          </section>

          <section className="panel general-ledger-panel">
            <div className="panel-heading"><div><p className="eyebrow">ACCOUNTING · PHASE 1.34</p><h2>General Ledger</h2></div><div className="general-ledger-heading-actions"><span className="count-chip">All accounts</span><button type="button" className="button button-small button-ghost" disabled={generalLedgerExportBusy || !selected || !generalLedger} onClick={exportGeneralLedgerCSV}>{generalLedgerExportBusy ? "Exporting…" : "Export CSV"}</button>
              <button type="button" className="button button-small button-ghost" disabled={generalLedgerExportBusy || !selected || !generalLedger} onClick={() => exportGeneralLedgerDocument("xlsx")}>Export Excel</button>
              <button type="button" className="button button-small button-ghost" disabled={generalLedgerExportBusy || !selected || !generalLedger} onClick={() => exportGeneralLedgerDocument("pdf")}>Export PDF</button></div></div>
            <p className="muted">Review posted journal activity across every account in the active workspace for a selected posting-date range.</p>
            <form className="general-ledger-filter" onSubmit={loadGeneralLedger}>
              <label>From date<input type="date" value={generalLedgerStart} onChange={(e) => setGeneralLedgerStart(e.target.value)} /></label>
              <label>To date<input type="date" value={generalLedgerEnd} onChange={(e) => setGeneralLedgerEnd(e.target.value)} /></label>
              <button className="button button-primary" disabled={generalLedgerBusy || !selected}>{generalLedgerBusy ? "Loading…" : "Load General Ledger"}</button>
            </form>
            {generalLedger && <>
              <div className="report-kpis ledger-kpis">
                <div><small>Transactions</small><strong>{generalLedger.entries.length}</strong></div>
                <div><small>Total debit</small><strong>{generalLedger.entries.reduce((sum, row) => sum + Number(row.debit), 0).toFixed(2)}</strong></div>
                <div><small>Total credit</small><strong>{generalLedger.entries.reduce((sum, row) => sum + Number(row.credit), 0).toFixed(2)}</strong></div>
              </div>
              {generalLedger.entries.length ? <div className="table-wrap ledger-table"><table><thead><tr><th>Date</th><th>Journal</th><th>Account</th><th>Narration / description</th><th>Debit</th><th>Credit</th></tr></thead><tbody>
                {generalLedger.entries.map((line, index) => <tr key={`${line.entry_id}-${line.account_id}-${index}`}><td>{line.entry_date}</td><td>{line.entry_number}</td><td><strong>{line.account_code} · {line.account_name}</strong></td><td><strong>{line.narration}</strong>{line.description && <small>{line.description}</small>}</td><td>{line.debit}</td><td>{line.credit}</td></tr>)}
              </tbody></table></div> : <p className="empty-state">No posted journal lines match this date range.</p>}
              <p className="muted">Read-only report. Draft journal entries are excluded. Debit and credit totals are calculated from the returned ledger lines.</p>
            </>}
          </section>

          <section className="panel account-ledger-panel">
            <div className="panel-heading"><div><p className="eyebrow">ACCOUNTING · PHASE 1.33</p><h2>Account ledger</h2></div><span className="count-chip">Posted entries only</span></div>
            <p className="muted">Review an account's transactions with its opening and running balances. Only posted journal entries are included.</p>
            <div className="ledger-toolbar">
              <button type="button" className="button button-ghost" disabled={ledgerBusy || !selected} onClick={loadLedgerAccounts}>{ledgerBusy ? "Loading…" : "Load / refresh accounts"}</button>
              <button type="button" className="button button-small button-ghost" disabled={accountLedgerExportBusy || !selected || !accountLedger} onClick={exportAccountLedgerCSV}>{accountLedgerExportBusy ? "Exporting…" : "Export CSV"}</button>
              <button type="button" className="button button-small button-ghost" disabled={accountLedgerExportBusy || !selected || !accountLedger} onClick={() => exportAccountLedgerDocument("xlsx")}>{accountLedgerExportBusy ? "Exporting…" : "Export Excel"}</button>
              <button type="button" className="button button-small button-ghost" disabled={accountLedgerExportBusy || !selected || !accountLedger} onClick={() => exportAccountLedgerDocument("pdf")}>Export PDF</button>
            </div>
            {ledgerAccounts.length > 0 && <form className="ledger-filter" onSubmit={viewAccountLedger}>
              <label>Account<select required value={ledgerAccountId} onChange={(e) => { setLedgerAccountId(e.target.value); setAccountLedger(null); }}><option value="">Select account</option>{ledgerAccounts.map((account) => <option key={account.id} value={account.id}>{account.code} · {account.name} ({account.account_type})</option>)}</select></label>
              <label>From date<input type="date" value={ledgerStartDate} onChange={(e) => setLedgerStartDate(e.target.value)} /></label>
              <label>To date<input type="date" value={ledgerEndDate} onChange={(e) => setLedgerEndDate(e.target.value)} /></label>
              <button className="button button-primary" disabled={ledgerBusy || !ledgerAccountId}>{ledgerBusy ? "Loading…" : "View ledger"}</button>
            </form>}
            {accountLedger && <>
              <div className="report-kpis ledger-kpis">
                <div><small>Opening balance (Dr +)</small><strong>{accountLedger.opening_balance_debit_positive}</strong></div>
                <div><small>Closing balance (Dr +)</small><strong>{accountLedger.closing_balance_debit_positive}</strong></div>
                <div><small>Transactions</small><strong>{accountLedger.entries.length}</strong></div>
              </div>
              <div className="table-wrap ledger-table"><table><thead><tr><th>Date</th><th>Journal</th><th>Narration / description</th><th>Debit</th><th>Credit</th><th>Running balance</th></tr></thead><tbody>
                {accountLedger.entries.map((line, index) => <tr key={`${line.entry_id}-${index}`}><td>{line.entry_date}</td><td>{line.entry_number}</td><td><strong>{line.narration}</strong>{line.description && <small>{line.description}</small>}</td><td>{line.debit}</td><td>{line.credit}</td><td>{line.running_balance}</td></tr>)}
              </tbody></table></div>
              {!accountLedger.entries.length && <p className="empty-state">No posted transactions match this account and date range.</p>}
              <p className="muted">Balances are debit-positive / credit-negative net balances. This viewer is read-only.</p>
            </>}
          </section>

          <section className="panel trial-balance-export">
            <div className="panel-heading"><div><p className="eyebrow">ACCOUNTING · PHASE 1.32</p><h2>Trial Balance export</h2></div><span className="count-chip">Posted entries only</span></div>
            <p className="muted">Download account-wise debit and credit balances for the selected posting-date range. Leave either date empty to keep that side open.</p>
            <div className="trial-balance-filter">
              <label>Period start<input type="date" value={trialBalanceStartDate} onChange={(e) => setTrialBalanceStartDate(e.target.value)} /></label>
              <label>Period end<input type="date" value={trialBalanceEndDate} onChange={(e) => setTrialBalanceEndDate(e.target.value)} /></label>
              <div className="trial-balance-actions">
                <button type="button" className="button button-primary" disabled={trialBalanceExportBusy || !selected} onClick={() => exportTrialBalance("xlsx")}>{trialBalanceExportBusy ? "Preparing…" : "Download Excel"}</button>
                <button type="button" className="button button-ghost" disabled={trialBalanceExportBusy || !selected} onClick={() => exportTrialBalance("pdf")}>Download PDF</button>
              </div>
            </div>
            <div className="trial-balance-actions"><button type="button" className="button button-ghost" disabled={trialBalanceMovementBusy || !selected || !trialBalanceStartDate || !trialBalanceEndDate} onClick={loadTrialBalanceMovement}>{trialBalanceMovementBusy ? "Loading…" : "View opening, movement & closing balances"}</button></div>
            <div className="trial-balance-actions"><button type="button" className="button button-primary" disabled={trialBalanceMovementExportBusy || !selected || !trialBalanceStartDate || !trialBalanceEndDate} onClick={() => exportTrialBalanceMovement("xlsx")}>{trialBalanceMovementExportBusy ? "Preparing…" : "Export Movement Excel"}</button><button type="button" className="button button-ghost" disabled={trialBalanceMovementExportBusy || !selected || !trialBalanceStartDate || !trialBalanceEndDate} onClick={() => exportTrialBalanceMovement("pdf")}>Export Movement PDF</button></div>
            {trialBalanceMovement && <div className="report-block"><h3>Trial Balance Movement <small>{trialBalanceMovement.start_date} to {trialBalanceMovement.end_date}</small></h3><div className="table-wrap"><table><thead><tr><th rowSpan={2}>Account</th><th colSpan={2}>Opening</th><th colSpan={2}>Period movement</th><th colSpan={2}>Closing</th></tr><tr><th>Debit</th><th>Credit</th><th>Debit</th><th>Credit</th><th>Debit</th><th>Credit</th></tr></thead><tbody>{trialBalanceMovement.accounts.map(row => <tr key={row.account_id}><td><strong>{row.account_code}</strong><small>{row.account_name} · {row.account_type}</small></td><td>{row.opening_debit}</td><td>{row.opening_credit}</td><td>{row.period_debit}</td><td>{row.period_credit}</td><td>{row.closing_debit}</td><td>{row.closing_credit}</td></tr>)}</tbody><tfoot><tr><th>Total</th><th>{trialBalanceMovement.opening_debit}</th><th>{trialBalanceMovement.opening_credit}</th><th>{trialBalanceMovement.period_debit}</th><th>{trialBalanceMovement.period_credit}</th><th>{trialBalanceMovement.closing_debit}</th><th>{trialBalanceMovement.closing_credit}</th></tr></tfoot></table></div><p className="muted">Opening: {trialBalanceMovement.opening_is_balanced ? "Balanced" : "Out of balance"} · Period: {trialBalanceMovement.period_is_balanced ? "Balanced" : "Out of balance"} · Closing: {trialBalanceMovement.closing_is_balanced ? "Balanced" : "Out of balance"}. Posted entries only.</p></div>}
            <p className="muted">Exports are read-only and use the active workspace. Only posted journal entries are included.</p>
          </section>

          {canViewAudit && <section className="panel audit-panel">
            <div className="panel-heading"><div><p className="eyebrow">GOVERNANCE · PHASE 1.31</p><h2>Accounting audit trail</h2></div><div className="audit-heading-actions"><span className="count-chip">{auditCount} matching events</span><button type="button" className="button button-small button-ghost" disabled={auditExportBusy} onClick={exportAuditTrail}>{auditExportBusy ? "Exporting…" : "Export filtered CSV"}</button></div></div>
            <form className="audit-filters" onSubmit={(event) => loadAuditTrail(event, 0)}>
              <label>Action<input value={auditAction} onChange={(e) => setAuditAction(e.target.value)} placeholder="e.g. journal_reversed" /></label>
              <label>Object type<input value={auditObjectType} onChange={(e) => setAuditObjectType(e.target.value)} placeholder="e.g. JournalEntry" /></label>
              <label>Object ID<input value={auditObjectId} onChange={(e) => setAuditObjectId(e.target.value)} placeholder="Record ID" /></label>
              <label>From date<input type="date" value={auditStartDate} onChange={(e) => setAuditStartDate(e.target.value)} /></label>
              <label>To date<input type="date" value={auditEndDate} onChange={(e) => setAuditEndDate(e.target.value)} /></label>
              <div className="audit-filter-actions"><button className="button button-primary" disabled={auditBusy}>{auditBusy ? "Searching…" : "Search audit trail"}</button><button type="button" className="button button-ghost" disabled={auditBusy} onClick={clearAuditFilters}>Clear filters</button></div>
            </form>
            {auditEvents.length === 0 ? <p className="empty-state">Search to view audit events. Access is limited to Owners, Administrators, and Accountants.</p> : <>
              <div className="table-wrap"><table><thead><tr><th>Time</th><th>Action</th><th>Record</th><th>Performed by</th><th>Metadata</th></tr></thead><tbody>
                {auditEvents.map((event) => <tr key={event.id}><td><strong>{new Date(event.created_at).toLocaleString()}</strong><small>Event #{event.id}</small></td><td><span className="audit-action">{event.action}</span></td><td>{event.object_type}<small>ID: {event.object_id}</small></td><td>{event.actor_email || (event.actor ? `User #${event.actor}` : "System")}</td><td><code className="audit-metadata">{JSON.stringify(event.metadata)}</code></td></tr>)}
              </tbody></table></div>
              <div className="audit-pagination"><span className="muted">Showing {auditOffset + 1}–{Math.min(auditOffset + auditEvents.length, auditCount)} of {auditCount}</span><div><button className="button button-small button-ghost" disabled={auditBusy || auditOffset === 0} onClick={() => loadAuditTrail(undefined, Math.max(0, auditOffset - auditPageSize))}>Previous</button><button className="button button-small button-ghost" disabled={auditBusy || auditOffset + auditPageSize >= auditCount} onClick={() => loadAuditTrail(undefined, auditOffset + auditPageSize)}>Next</button></div></div>
            </>}
            <p className="muted">Read-only audit history. Filters are applied within the active workspace; event metadata is displayed as recorded.</p>
          </section>}

          <section className="panel bank-panel">
              <div className="panel-heading"><div><p className="eyebrow">TREASURY · PHASE 1.27</p><h2>Bank reconciliation</h2></div><span className="count-chip">{bankStatements.length} statements</span></div>
              {bankStatements.length === 0 ? <p className="empty-state">No bank statements yet. Create a statement through the treasury API, then it will appear here.</p> : <>
                <div className="statement-list">{bankStatements.map((statement) => <button key={statement.id} className={activeStatementId === statement.id ? "statement-choice selected" : "statement-choice"} onClick={() => setActiveStatementId(statement.id)}><strong>{statement.statement_number}</strong><span>{statement.cash_bank_account_name} · {statement.start_date} to {statement.end_date}</span><small>{statement.matched_lines}/{statement.total_lines} matched · {statement.status}</small></button>)}</div>
                {bankStatements.filter((item) => item.id === activeStatementId).map((statement) => <div key={statement.id}>
                  <div className="bank-summary-grid"><div><small>UNMATCHED</small><strong>{statement.unmatched_lines}</strong></div><div><small>BANK CLOSING</small><strong>{statement.closing_balance}</strong></div><div><small>BOOK CLOSING</small><strong>{statement.expected_book_closing_balance}</strong></div><div><small>DIFFERENCE</small><strong>{statement.difference}</strong></div></div>
                  <div className="table-wrap"><table><thead><tr><th>Date / Details</th><th>Reference</th><th>Amount</th><th>Status / Action</th></tr></thead><tbody>
                    {bankLines.map((line) => <tr key={line.id}><td><strong>{line.transaction_date}</strong><small>{line.description || "—"}</small></td><td>{line.reference || "—"}</td><td>{line.amount}</td><td>{line.status === "matched" ? <span className="member-status active">Matched</span> : canManageTreasury ? <div className="match-actions"><button className="button button-small button-ghost" disabled={bankBusy || statement.status !== "open"} onClick={() => findSuggestions(line)}>Find matches</button>{suggestions[line.id]?.map((candidate) => <div className="suggestion" key={candidate.journal_line}><small>{candidate.entry_number} · {candidate.entry_date}{candidate.reference_match ? " · Reference hint" : ""}</small><span>{candidate.description} · {candidate.amount}</span><button className="button button-small button-primary" disabled={bankBusy} onClick={() => confirmMatch(line, candidate)}>Approve match</button></div>)}</div> : <span className="muted">Read-only access</span>}</td></tr>)}
                  </tbody></table></div>
                  <div className="reconcile-footer"><span className="muted">Only exact-amount posted entries are suggested. Every match requires manual approval.</span>{canManageTreasury && <button className="button button-primary" disabled={bankBusy || statement.status !== "open" || statement.unmatched_lines > 0} onClick={reconcileBankStatement}>Reconcile statement</button>}</div>
                </div>)}
              </>}
            </section>
\n          {selected && <>
            <section className="stats-grid">
              <article className="stat-card"><span>TEAM MEMBERS</span><strong>{members.length}</strong><small>Including inactive memberships</small></article>
              <article className="stat-card"><span>INVITATIONS</span><strong>{invitations.filter((i) => !i.accepted_at && !i.revoked_at && new Date(i.expires_at) > new Date()).length}</strong><small>Pending invitations</small></article>
              <article className="stat-card"><span>YOUR ACCESS</span><strong>{roleLabels[selected.role]}</strong><small>Workspace permission level</small></article>
            </section>

            {canManage && <section className="panel"><div className="panel-heading"><div><p className="eyebrow">ACCESS CONTROL</p><h2>Invite a team member</h2></div></div><form onSubmit={sendInvitation} className="invite-form"><label>Email address<input required type="email" value={inviteEmail} onChange={(e) => setInviteEmail(e.target.value)} placeholder="colleague@company.com" /></label><label>Role<select value={inviteRole} onChange={(e) => setInviteRole(e.target.value as Role)}><option value="staff">Staff</option><option value="accountant">Accountant</option><option value="viewer">Viewer</option>{isOwner && <option value="admin">Administrator</option>}</select></label><button className="button button-primary" disabled={busy}>Send invitation</button></form><p className="muted">Invitations expire after seven days. Administrator access can only be granted by the workspace owner.</p></section>}

            <section className="panel"><div className="panel-heading"><div><p className="eyebrow">PEOPLE & PERMISSIONS</p><h2>Team members</h2></div><span className="count-chip">{members.length} total</span></div>
              {members.length ? <div className="table-wrap"><table><thead><tr><th>Member</th><th>Role</th><th>Status</th>{canManage && <th>Manage</th>}</tr></thead><tbody>{members.map((m) => <tr key={m.id}><td><strong>{m.username}</strong><small>{m.email}</small></td><td>{roleLabels[m.role]}</td><td><span className={m.is_active ? "member-status active" : "member-status inactive"}>{m.is_active ? "Active" : "Inactive"}</span></td>{canManage && <td>{m.role !== "owner" && <div className="row-actions"><select aria-label={`Role for ${m.email}`} value={m.role} disabled={!isOwner && m.role === "admin"} onChange={(e) => updateMember(m, { role: e.target.value as Role })}><option value="admin" disabled={!isOwner}>Administrator</option><option value="accountant">Accountant</option><option value="staff">Staff</option><option value="viewer">Viewer</option></select><button className="button button-small button-ghost" onClick={() => updateMember(m, { is_active: !m.is_active })}>{m.is_active ? "Deactivate" : "Activate"}</button></div>}</td>}</tr>)}</tbody></table></div> : <p className="empty-state">No team members found in this workspace.</p>}
            </section>

            {canManage && <section className="panel"><div className="panel-heading"><div><p className="eyebrow">PENDING & HISTORY</p><h2>Invitations</h2></div><span className="count-chip">{invitations.length} records</span></div>{invitations.length ? <div className="table-wrap"><table><thead><tr><th>Email</th><th>Role</th><th>Sent</th><th>Expires</th><th>Status</th></tr></thead><tbody>{invitations.map((i) => { const state = i.accepted_at ? "Accepted" : i.revoked_at ? "Revoked" : new Date(i.expires_at) < new Date() ? "Expired" : "Pending"; return <tr key={i.id}><td>{i.email}</td><td>{roleLabels[i.role]}</td><td>{new Date(i.created_at).toLocaleDateString()}</td><td>{new Date(i.expires_at).toLocaleDateString()}</td><td><span className={`member-status ${state.toLowerCase()}`}>{state}</span></td></tr>; })}</tbody></table></div> : <p className="empty-state">No invitations have been sent yet.</p>}</section>}
          </>}

          <section className="panel create-workspace"><div className="panel-heading"><div><p className="eyebrow">NEW BUSINESS</p><h2>Create a workspace</h2></div></div><form onSubmit={createTenant} className="form-grid two-columns"><label>Business / workspace name<input required value={tenantName} onChange={(e) => setTenantName(e.target.value)} placeholder="Example: ABC Traders" /></label><label>Workspace slug<input required value={tenantSlug} onChange={(e) => setTenantSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-"))} placeholder="abc-traders" /></label><label>Legal name<input value={legalName} onChange={(e) => setLegalName(e.target.value)} /></label><label>NTN / Tax registration number<input value={taxNumber} onChange={(e) => setTaxNumber(e.target.value)} /></label><button className="button button-primary" disabled={busy}>Create workspace</button></form></section>
        </div>
      )}
      <footer>© {new Date().getFullYear()} OraSoft Technologies <span>FBR Smart Tax ERP · Accounting, Tax & Treasury</span></footer>
    </main>
  );
}

export default App;
