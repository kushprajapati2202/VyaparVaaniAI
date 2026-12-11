import React, { useEffect, useState } from 'react';
import { BarChart3, Gauge, Hand, IndianRupee, Languages, ShieldAlert, ShieldCheck, Timer, RefreshCw, TrendingUp } from 'lucide-react';
import { DailyMetrics, ImpactMetrics } from '../../types';
import { api } from '../../services/api';

interface AnalyticsPageProps {
  metrics: DailyMetrics | null;
}

const LANG_LABELS: Record<string, string> = {
  gu: 'ગુજરાતી', hi: 'हिन्दी', en: 'English', hinglish: 'Hinglish', gujlish: 'Gujlish', ta: 'தமிழ்', tanglish: 'Tanglish',
  mr: 'मराठी', bn: 'বাংলা', te: 'తెలుగు', kn: 'ಕನ್ನಡ', ml: 'മലയാളം', pa: 'ਪੰਜਾਬੀ', other: 'Other',
};

const fmt = (v: number | null | undefined, suffix = '') => (v == null ? '-' : `${v.toLocaleString('en-IN')}${suffix}`);

export const AnalyticsPage: React.FC<AnalyticsPageProps> = () => {
  const [impact, setImpact] = useState<ImpactMetrics | null>(null);
  const [loading, setLoading] = useState(false);
  const [simTxnsPerDay, setSimTxnsPerDay] = useState(15);
  const [simAvgTicket, setSimAvgTicket] = useState(1200);
  const [simMissPct, setSimMissPct] = useState(2);

  const load = async () => {
    setLoading(true);
    try { setImpact(await api.getImpact()); } catch { /* backend offline */ } finally { setLoading(false); }
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);

  const m = impact;
  const langTotal = m ? Object.values(m.languages).reduce((a, b) => a + b, 0) : 0;
  const voiceSec = m?.avg_voice_txn_seconds;
  const savedPct = m && voiceSec ? Math.round(100 * (1 - voiceSec / m.manual_seconds_per_txn)) : null;
  const valueProtected = (m?.khata_value_captured_inr ?? 0) + (m?.credit_blocked_inr ?? 0);
  const aiCost = m?.total_ai_cost_inr ?? 0;
  const costPctOfProtected = valueProtected > 0 && aiCost > 0 ? ((aiCost / valueProtected) * 100).toFixed(2) : null;
  const protectedPerRupee = valueProtected > 0 && aiCost > 0 ? Math.round(valueProtected / aiCost) : null;

  const measuredMissPct = Number(m?.assumptions?.manual_missed_entry_percent ?? 0);
  const effectiveMissPct = measuredMissPct > 0 ? measuredMissPct : simMissPct;
  const measuredCostPerTxn = m?.cost_per_transaction_inr ?? null;
  const monthlyTxns = simTxnsPerDay * 30;
  const monthlyCreditGmv = monthlyTxns * simAvgTicket;
  const monthlyMissSaved = Math.round((monthlyCreditGmv * effectiveMissPct) / 100);
  const monthlyAiCost = measuredCostPerTxn != null ? Math.round(monthlyTxns * measuredCostPerTxn) : null;
  const monthlyHoursSaved = voiceSec != null && m
    ? ((monthlyTxns * Math.max(0, m.manual_seconds_per_txn - voiceSec)) / 3600).toFixed(1)
    : null;

  return (
    <div className="max-w-[1400px] mx-auto p-4 sm:p-6 space-y-6">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2"><BarChart3 className="w-5 h-5 text-saffron-400" />Agent Impact & Unit Economics</h1>
          <p className="text-xs text-slate-400 mt-1">Every number below is measured from real voice-agent activity in this deployment. Assumptions are labelled.</p>
        </div>
        <button onClick={load} className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-bold bg-saffron-500/15 text-saffron-400 border border-saffron-500/30">
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />Live · {m?.voice_sessions ?? 0} voice sessions
        </button>
      </div>

      {!m || m.transactions_completed + m.undone === 0 ? (
        <div className="p-6 rounded-3xl bg-surface border border-dashed border-border text-center text-xs text-slate-400">
          No voice transactions yet. Complete an order or payment on the Voice Counter and the metrics fill in automatically.
        </div>
      ) : null}

      {/* Headline KPIs */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Kpi icon={<BarChart3 className="w-4 h-4" />} label="Transactions completed by voice" value={fmt(m?.transactions_completed)}
          sub={`${fmt(m?.orders_completed)} orders · ${fmt(m?.payments_completed)} payments · ${fmt(m?.undone)} undone`} tone="text-saffron-400" />
        <Kpi icon={<Hand className="w-4 h-4" />} label="Straight-through automation" value={fmt(m?.automation_rate_percent, '%')}
          sub={`${fmt(m?.human_touch_rate_percent, '%')} routed to owner approval (${fmt(m?.approvals_required)})`} tone="text-emerald-400" />
        <Kpi icon={<Gauge className="w-4 h-4" />} label="Voice response latency" value={fmt(m?.avg_response_latency_ms, ' ms')}
          sub={`p90 ${fmt(m?.p90_response_latency_ms, ' ms')} · conversational ${fmt(m?.response_latency_by_kind?.direct?.avg_ms, ' ms')} · with shop-system tools ${fmt(m?.response_latency_by_kind?.tool?.avg_ms, ' ms')} (tool exec ${fmt(m?.avg_tool_latency_ms, ' ms')})`} tone="text-cyan-300" />
        <Kpi icon={<ShieldAlert className="w-4 h-4" />} label="Exceptions caught before writing" value={fmt(m?.exceptions_caught)}
          sub={`${fmt(m?.corrections_handled)} spoken corrections handled`} tone="text-amber-300" />
      </div>

      {/* Money protected: the headline ROI, read from the ledger */}
      <div className="p-5 sm:p-6 rounded-3xl bg-surface border border-emerald-500/30 space-y-4">
        <div>
          <h2 className="text-sm font-bold text-white flex items-center gap-2"><ShieldCheck className="w-4 h-4 text-emerald-400" />Money protected</h2>
          <p className="text-[11px] text-slate-500 mt-1">Read from the khata and approvals tables. Undone orders, reversed payments and orders the shopkeeper withdrew are excluded.</p>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <Money label="Khata entries captured by voice" value={m?.khata_value_captured_inr}
            sub={`₹${fmt(m?.khata_credit_sales_inr)} udhaar sales · ₹${fmt(m?.khata_payments_inr)} payments, none left to memory`} tone="text-emerald-400" />
          <Money label="Out-of-policy credit stopped for owner" value={m?.credit_held_for_owner_inr}
            sub={`${fmt(m?.credit_held_count)} ${m?.credit_held_count === 1 ? "order" : "orders"} · ₹${fmt(m?.credit_approved_inr)} approved by owner`} tone="text-amber-300" />
          <Money label="Credit blocked (owner rejected)" value={m?.credit_blocked_inr}
            sub="Udhaar that never left the shop" tone="text-rose-300" />
        </div>
        <p className="text-xs text-slate-300 border-t border-border/60 pt-3">
          {m?.missed_entry_value_avoided_inr != null
            ? <>At the measured manual miss rate of {m.assumptions?.manual_missed_entry_percent}%, about <b className="text-emerald-400">₹{fmt(m.missed_entry_value_avoided_inr)}</b> would have gone unrecorded on paper, against ₹{fmt(m.total_ai_cost_inr)} of AI cost.</>
            : <>Using a <b className="text-slate-200">{simMissPct}%</b> missed-entry scenario below, this session&apos;s ₹{fmt(Math.round(valueProtected))} protected avoids ~<b className="text-emerald-400">₹{fmt(Math.round((valueProtected * simMissPct) / 100))}</b> in unrecorded leakage (override via <span className="font-mono">MANUAL_MISSED_ENTRY_PERCENT</span> after shop field check).</>}
          {protectedPerRupee != null && costPctOfProtected != null && (
            <> · <b className="text-emerald-400">₹{fmt(protectedPerRupee)}</b> protected per ₹1 of Gemini cost ({costPctOfProtected}% of value).</>
          )}
        </p>
      </div>

      {/* Time & money */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="p-5 sm:p-6 rounded-3xl bg-surface border border-border space-y-4">
          <h2 className="text-sm font-bold text-white flex items-center gap-2"><Timer className="w-4 h-4 text-saffron-400" />Time per transaction</h2>
          <Bar label="Manual (khata diary + billing app) · assumption" seconds={m?.manual_seconds_per_txn ?? 0} max={m?.manual_seconds_per_txn ?? 1} cls="bg-slate-500" />
          <Bar label="Voice: proposal → confirmed · measured" seconds={voiceSec ?? 0} max={m?.manual_seconds_per_txn ?? 1} cls="bg-saffron-500" />
          <p className="text-xs text-slate-300">
            {savedPct != null ? <><b className="text-emerald-400">{savedPct}% faster</b>, {fmt(m?.time_saved_minutes)} min saved so far ≈ ₹{fmt(m?.labour_saved_inr)} of counter time.</> : 'Waiting for the first measured transaction.'}
          </p>
        </div>

        <div className="p-5 sm:p-6 rounded-3xl bg-surface border border-border space-y-3">
          <h2 className="text-sm font-bold text-white flex items-center gap-2"><IndianRupee className="w-4 h-4 text-saffron-400" />Unit economics (Gemini Live)</h2>
          <Row k="Total AI cost so far (token usage × list price)" v={`₹${fmt(m?.total_ai_cost_inr)}`} />
          <Row k="AI cost per completed transaction" v={m?.cost_per_transaction_inr != null ? `₹${m.cost_per_transaction_inr}` : '-'} />
          <Row k="AI cost as % of credit protected" v={costPctOfProtected != null ? `${costPctOfProtected}%` : '-'} />
          <Row k="Shop subscription (base tier assumption)" v={`₹${fmt(m?.subscription_price_inr)}/month`} />
          <Row k="Transactions/month covered by base tier" v={fmt(m?.breakeven_txns_per_month)} />
          <p className="text-[11px] text-slate-500 pt-1">
            Prices: {m?.assumptions?.live_model} audio in ${m?.assumptions?.price_input_audio_usd_per_m}/M tok, audio out ${m?.assumptions?.price_output_audio_usd_per_m}/M tok, ₹{m?.assumptions?.usd_to_inr}/USD. Usage-tiered pricing keeps gross margin positive above the base tier.
          </p>
        </div>
      </div>

      {/* Interactive Monthly ROI & Scale Simulator */}
      <div className="p-5 sm:p-6 rounded-3xl bg-surface border border-border space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-bold text-white flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-emerald-400" />Monthly Shop ROI &amp; Scale Projection (Scenario Simulator)
            </h2>
            <p className="text-[11px] text-slate-500 mt-0.5">
              Combines measured AI cost/latency from this deployment with adjustable shop volume assumptions (cash sales excluded).
            </p>
          </div>
          <span className="text-[11px] font-mono px-2.5 py-1 rounded-lg bg-background border border-border text-slate-300">
            {monthlyTxns.toLocaleString('en-IN')} credit txns/mo · ₹{monthlyCreditGmv.toLocaleString('en-IN')} khata GMV
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <Slider label="Credit sales + payments / day" value={simTxnsPerDay} min={5} max={60} step={1} unit=" txns" onChange={setSimTxnsPerDay} />
          <Slider label="Average credit ticket" value={simAvgTicket} min={300} max={5000} step={100} prefix="₹" onChange={setSimAvgTicket} />
          <Slider
            label={measuredMissPct > 0 ? 'Missed-entry rate (measured)' : 'Missed-entry rate (scenario)'}
            value={effectiveMissPct}
            min={0.5}
            max={10}
            step={0.5}
            unit="%"
            disabled={measuredMissPct > 0}
            onChange={setSimMissPct}
          />
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-1">
          <Money
            label="Estimated monthly leakage avoided"
            value={monthlyMissSaved}
            sub={`${effectiveMissPct}% of ₹${monthlyCreditGmv.toLocaleString('en-IN')} monthly credit flow`}
            tone="text-emerald-400"
          />
          <Money
            label="Projected monthly Gemini Live cost"
            value={monthlyAiCost}
            sub={measuredCostPerTxn != null ? `${monthlyTxns} txns × ₹${measuredCostPerTxn} measured/txn` : 'Run 1 voice txn to populate measured cost/txn'}
            tone="text-saffron-400"
          />
          <div className="p-4 rounded-2xl bg-background/60 border border-border/60">
            <div className="text-[11px] font-semibold text-slate-400 mb-1">Counter time saved / month</div>
            <div className="text-2xl font-display font-bold text-cyan-300">{monthlyHoursSaved != null ? `${monthlyHoursSaved} hrs` : '-'}</div>
            <p className="text-[11px] text-slate-500 mt-1.5">
              {monthlyAiCost != null && monthlyAiCost > 0
                ? `Projected ${Math.round(monthlyMissSaved / monthlyAiCost)}× return on AI cost (before bad-credit blocks)`
                : 'Measured voice duration vs manual baseline'}
            </p>
          </div>
        </div>
      </div>

      {/* Languages & exceptions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="p-5 sm:p-6 rounded-3xl bg-surface border border-border space-y-3">
          <h2 className="text-sm font-bold text-white flex items-center gap-2"><Languages className="w-4 h-4 text-saffron-400" />Languages used (as detected by Gemini)</h2>
          {langTotal === 0 && <p className="text-xs text-slate-500">No data yet.</p>}
          {m && Object.entries(m.languages).map(([code, n]) => (
            <Bar key={code} label={`${LANG_LABELS[code] ?? code} · ${n}`} seconds={n} max={langTotal} cls="bg-emerald-500" unit="" />
          ))}
        </div>
        <div className="p-5 sm:p-6 rounded-3xl bg-surface border border-border space-y-3">
          <h2 className="text-sm font-bold text-white flex items-center gap-2"><ShieldAlert className="w-4 h-4 text-amber-300" />Exceptions handled (errors avoided)</h2>
          {m && Object.keys(m.exceptions_by_code).length === 0 && <p className="text-xs text-slate-500">No exceptions yet.</p>}
          {m && Object.entries(m.exceptions_by_code).map(([code, n]) => <Row key={code} k={code.replace(/_/g, ' ').toLowerCase()} v={String(n)} />)}
        </div>
      </div>
    </div>
  );
};

const Kpi: React.FC<{ icon: React.ReactNode; label: string; value: string; sub: string; tone: string }> = ({ icon, label, value, sub, tone }) => (
  <div className="p-4 sm:p-5 rounded-3xl bg-surface border border-border">
    <div className="text-[11px] font-semibold text-slate-400 mb-1 flex items-center gap-1.5">{icon}{label}</div>
    <div className={`text-2xl sm:text-3xl font-display font-bold ${tone}`}>{value}</div>
    <p className="text-[11px] text-slate-500 mt-1.5">{sub}</p>
  </div>
);

const Money: React.FC<{ label: string; value: number | null | undefined; sub: string; tone: string }> = ({ label, value, sub, tone }) => (
  <div className="p-4 rounded-2xl bg-background/60 border border-border/60">
    <div className="text-[11px] font-semibold text-slate-400 mb-1">{label}</div>
    <div className={`text-2xl font-display font-bold ${tone}`}>{value == null ? '-' : `₹${fmt(value)}`}</div>
    <p className="text-[11px] text-slate-500 mt-1.5">{sub}</p>
  </div>
);

const Row: React.FC<{ k: string; v: string }> = ({ k, v }) => (
  <div className="flex items-center justify-between text-xs gap-3 border-b border-border/60 pb-2"><span className="text-slate-400 first-letter:uppercase">{k}</span><span className="font-mono font-semibold text-white">{v}</span></div>
);

const Bar: React.FC<{ label: string; seconds: number; max: number; cls: string; unit?: string }> = ({ label, seconds, max, cls, unit = ' s' }) => (
  <div className="space-y-1">
    <div className="flex justify-between text-[11px] text-slate-400"><span>{label}</span><span className="font-mono text-slate-200">{unit ? `${seconds}${unit}` : ''}</span></div>
    <div className="h-2.5 rounded-full bg-background overflow-hidden"><div className={`h-full rounded-full ${cls}`} style={{ width: `${Math.min(100, (100 * seconds) / Math.max(max, 1))}%` }} /></div>
  </div>
);

const Slider: React.FC<{
  label: string; value: number; min: number; max: number; step: number;
  unit?: string; prefix?: string; disabled?: boolean; onChange: (v: number) => void;
}> = ({ label, value, min, max, step, unit = '', prefix = '', disabled, onChange }) => (
  <label className="block p-3 rounded-2xl bg-background/60 border border-border/60 space-y-2">
    <div className="flex justify-between text-[11px] text-slate-400">
      <span>{label}</span>
      <span className="font-mono font-semibold text-white">{prefix}{value.toLocaleString('en-IN')}{unit}</span>
    </div>
    <input
      type="range"
      min={min}
      max={max}
      step={step}
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(Number(e.target.value))}
      className="w-full accent-saffron-500 cursor-pointer disabled:opacity-50"
    />
  </label>
);
