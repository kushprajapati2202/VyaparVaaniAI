import React, { useEffect, useState } from 'react';
import { Users, Phone, MapPin, Plus, CheckCircle2, Search, X, UserPlus } from 'lucide-react';
import { Customer } from '../../types';
import { api } from '../../services/api';

interface CustomersPageProps {
  customers: Customer[];
  loading?: boolean;
  onRefresh?: () => void;
}

export const CustomersPage: React.FC<CustomersPageProps> = ({ customers, loading, onRefresh }) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [paymentModalCustomer, setPaymentModalCustomer] = useState<Customer | null>(null);
  const [paymentAmount, setPaymentAmount] = useState('');
  const [paymentMode, setPaymentMode] = useState('CASH');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [successMessage, setSuccessMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');

  const [addOpen, setAddOpen] = useState(false);
  const [newName, setNewName] = useState('');
  const [newPhone, setNewPhone] = useState('');
  const [newAddress, setNewAddress] = useState('');
  const [newLimit, setNewLimit] = useState('10000');
  const [addError, setAddError] = useState('');
  const [adding, setAdding] = useState(false);

  const filteredCustomers = customers.filter((c) =>
    c.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
    c.phone.includes(searchQuery)
  );

  const closeModal = () => {
    setPaymentModalCustomer(null);
    setPaymentAmount('');
    setSuccessMessage('');
    setErrorMessage('');
  };

  const closeAddModal = () => {
    setAddOpen(false);
    setNewName('');
    setNewPhone('');
    setNewAddress('');
    setNewLimit('10000');
    setAddError('');
  };

  useEffect(() => {
    if (!paymentModalCustomer && !addOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (paymentModalCustomer) closeModal();
        if (addOpen) closeAddModal();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [paymentModalCustomer, addOpen]);

  const handleCreateCustomer = async () => {
    const name = newName.trim();
    const phone = newPhone.trim();
    const limit = Number(newLimit);
    if (!name || !phone) {
      setAddError('Enter both customer name and phone number.');
      return;
    }
    if (!Number.isFinite(limit) || limit < 0) {
      setAddError('Credit limit must be ₹0 or greater.');
      return;
    }
    setAdding(true);
    setAddError('');
    try {
      await api.createCustomer({ name, phone, address: newAddress.trim() || undefined, credit_limit: limit });
      onRefresh?.();
      closeAddModal();
    } catch (e: any) {
      setAddError(e?.message || 'Failed to add customer.');
    } finally {
      setAdding(false);
    }
  };

  const handleRecordPayment = async () => {
    if (!paymentModalCustomer) return;
    const amount = Number(paymentAmount);
    if (!Number.isFinite(amount) || amount <= 0) {
      setErrorMessage('Enter a valid payment amount greater than ₹0.');
      return;
    }
    setIsSubmitting(true);
    setErrorMessage('');
    try {
      await api.recordPayment(paymentModalCustomer.id, amount, paymentMode);
      setSuccessMessage(`₹${amount.toLocaleString('en-IN')} payment recorded for ${paymentModalCustomer.name}!`);
      onRefresh?.();
      setTimeout(closeModal, 900);
    } catch (e: any) {
      setErrorMessage(e?.message || 'Failed to record payment. Please check your connection and retry.');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="max-w-[1400px] mx-auto p-4 sm:p-6 space-y-6">
      
      {/* Header */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-white flex items-center gap-2">
            <Users className="w-5 h-5 text-saffron-400" />
            <span>Customers & Khata Ledger</span>
          </h1>
          <p className="text-xs text-slate-400 mt-1">
            Phonetic name matching (રાહુલ, અમિત, મહેશ), credit limit policies, and instant payment recording.
          </p>
        </div>
        
        <div className="flex items-center gap-2 self-stretch sm:self-auto">
          <span className="text-xs font-mono px-3.5 py-1.5 bg-card border border-border rounded-xl text-slate-300">
            Active Accounts: <strong className="text-white">{filteredCustomers.length}</strong> / {customers.length}
          </span>
          <button
            onClick={() => { setAddError(''); setAddOpen(true); }}
            className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-xs font-bold bg-saffron-500 hover:bg-saffron-600 text-slate-950 transition-all"
          >
            <UserPlus className="w-3.5 h-3.5" />
            <span>Add Customer</span>
          </button>
        </div>
      </div>

      {/* Search Input Bar */}
      <div className="bg-surface border border-border rounded-2xl p-4 shadow-sm">
        <div className="relative w-full sm:w-80">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search customer by name or phone..."
            className="w-full bg-background border border-border rounded-xl pl-9 pr-3 py-2 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-saffron-500 transition-colors"
          />
        </div>
      </div>

      {/* Customers List */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {filteredCustomers.map((cust) => {
          const utilization = cust.credit_limit > 0 ? (cust.outstanding_balance / cust.credit_limit) * 100 : 0;
          const isHighRisk = utilization >= 75;

          return (
            <div key={cust.id} className="bg-surface border border-border rounded-3xl p-5 shadow-sm space-y-4 hover:border-border-strong transition-all flex flex-col justify-between">
              <div>
                <div className="flex items-start justify-between gap-2">
                  <h3 className="text-base font-bold text-white">{cust.name}</h3>
                  <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold shrink-0 ${
                    isHighRisk 
                      ? 'bg-amber-500/15 text-amber-400 border border-amber-500/30' 
                      : 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                  }`}>
                    {isHighRisk ? 'High Risk' : 'Good Standing'}
                  </span>
                </div>

                <div className="mt-2 space-y-1 text-xs text-slate-400">
                  <div className="flex items-center gap-1.5">
                    <Phone className="w-3.5 h-3.5 text-saffron-400 shrink-0" />
                    <span>{cust.phone}</span>
                  </div>
                  {cust.address && (
                    <div className="flex items-center gap-1.5 text-[11px] text-slate-400 min-w-0">
                      <MapPin className="w-3.5 h-3.5 shrink-0" />
                      <span className="truncate">{cust.address}</span>
                    </div>
                  )}
                </div>
              </div>

              {/* Credit Status Card */}
              <div className="p-3.5 rounded-2xl bg-card border border-border space-y-2.5 my-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-400">Outstanding Balance:</span>
                  <span className="font-mono font-bold text-white text-sm">
                    ₹{cust.outstanding_balance.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                  </span>
                </div>
                <div className="flex items-center justify-between text-xs">
                  <span className="text-slate-400">Credit Limit:</span>
                  <span className="font-mono font-medium text-slate-300">
                    ₹{cust.credit_limit.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                  </span>
                </div>

                {/* Utilization Progress Bar */}
                <div className="space-y-1 pt-1">
                  <div className="flex justify-between text-[10px] text-slate-400">
                    <span>Credit Utilization</span>
                    <span className={isHighRisk ? 'text-amber-400 font-bold' : 'text-slate-300'}>
                      {utilization.toFixed(1)}%
                    </span>
                  </div>
                  <div className="w-full bg-background h-1.5 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-300 ${
                        isHighRisk ? 'bg-amber-400' : 'bg-primary'
                      }`}
                      style={{ width: `${Math.min(100, utilization)}%` }}
                    />
                  </div>
                </div>
              </div>

              {/* Quick Action Button: Record Payment */}
              <button
                onClick={() => { setErrorMessage(''); setSuccessMessage(''); setPaymentModalCustomer(cust); }}
                className="w-full py-2.5 rounded-xl bg-card hover:bg-white/[0.06] text-saffron-400 font-bold text-xs border border-saffron-500/30 flex items-center justify-center gap-1.5 transition-all active:scale-95"
              >
                <Plus className="w-4 h-4" />
                <span>Record Payment (જમા કરો)</span>
              </button>
            </div>
          );
        })}
      </div>

      {filteredCustomers.length === 0 && (
        <div className="bg-surface border border-border rounded-3xl p-10 text-center text-slate-400 text-xs">
          {loading ? 'Loading khata accounts…' : 'No matching customers found.'}
        </div>
      )}

      {/* Record Payment Dialog Modal */}
      {paymentModalCustomer && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4" onClick={closeModal}>
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="payment-modal-title"
            className="bg-surface border border-border rounded-3xl p-6 max-w-md w-full shadow-2xl space-y-4 relative"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              aria-label="Close payment modal"
              onClick={closeModal}
              className="absolute right-4 top-4 text-slate-400 hover:text-white p-1 rounded-lg"
            >
              <X className="w-5 h-5" />
            </button>

            <div>
              <span className="text-[10px] font-bold text-saffron-400 uppercase tracking-wider">Khata Payment</span>
              <h2 id="payment-modal-title" className="text-lg font-bold text-white mt-0.5">Receive Payment from {paymentModalCustomer.name}</h2>
              <p className="text-xs text-slate-400">
                Current outstanding balance: <strong className="text-white">₹{paymentModalCustomer.outstanding_balance.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</strong>
              </p>
            </div>

            {errorMessage && (
              <div className="p-3 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-300 text-xs">
                {errorMessage}
              </div>
            )}

            {successMessage ? (
              <div className="p-4 rounded-2xl bg-emerald-500/20 border border-emerald-500/40 text-emerald-300 text-xs flex items-center gap-2">
                <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
                <span className="font-semibold">{successMessage}</span>
              </div>
            ) : (
              <div className="space-y-3 pt-2">
                <div>
                  <label htmlFor="payment-amount-input" className="text-xs text-slate-300 block mb-1">Payment Amount (₹)</label>
                  <input
                    id="payment-amount-input"
                    type="number"
                    min="1"
                    step="any"
                    value={paymentAmount}
                    onChange={(e) => { setPaymentAmount(e.target.value); if (errorMessage) setErrorMessage(''); }}
                    placeholder="Enter amount (e.g. 2000)"
                    className="w-full bg-background border border-border rounded-xl px-4 py-2.5 text-sm font-mono text-white focus:outline-none focus:border-saffron-500"
                  />
                </div>

                <div>
                  <label className="text-xs text-slate-300 block mb-1">Payment Mode</label>
                  <div className="grid grid-cols-2 gap-2">
                    {['CASH', 'UPI'].map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => setPaymentMode(m)}
                        className={`py-2 rounded-xl text-xs font-bold border transition-all ${
                          paymentMode === m
                            ? 'bg-saffron-500 text-slate-950 border-saffron-500 font-extrabold'
                            : 'bg-card text-slate-300 border-border'
                        }`}
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="pt-2 flex items-center gap-2">
                  <button
                    disabled={isSubmitting || !paymentAmount}
                    onClick={handleRecordPayment}
                    className="flex-1 py-3 rounded-xl bg-emerald-500 hover:bg-emerald-600 disabled:opacity-50 disabled:cursor-not-allowed text-slate-950 font-bold text-xs flex items-center justify-center gap-1.5 shadow-glow-emerald transition-all"
                  >
                    <CheckCircle2 className="w-4 h-4" />
                    <span>{isSubmitting ? 'Recording...' : 'Confirm Receipt (જમા)'}</span>
                  </button>
                  <button
                    onClick={closeModal}
                    className="px-4 py-3 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-semibold border border-border"
                  >
                    Cancel
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Add Customer Dialog Modal */}
      {addOpen && (
        <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4" onClick={closeAddModal}>
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="add-customer-title"
            className="bg-surface border border-border rounded-3xl p-6 max-w-md w-full shadow-2xl space-y-4 relative"
            onClick={(e) => e.stopPropagation()}
          >
            <button aria-label="Close add customer modal" onClick={closeAddModal} className="absolute right-4 top-4 text-slate-400 hover:text-white p-1 rounded-lg">
              <X className="w-5 h-5" />
            </button>
            <div>
              <span className="text-[10px] font-bold text-saffron-400 uppercase tracking-wider">New Khata Account</span>
              <h2 id="add-customer-title" className="text-lg font-bold text-white mt-0.5">Add Khata Customer</h2>
            </div>
            {addError && <div className="p-3 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-300 text-xs">{addError}</div>}
            <div className="space-y-3">
              <div>
                <label htmlFor="cust-name" className="text-xs text-slate-300 block mb-1">Customer / Shop Name</label>
                <input id="cust-name" type="text" value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="e.g. Ramesh Provision" className="w-full bg-background border border-border rounded-xl px-3.5 py-2 text-xs text-white focus:outline-none focus:border-saffron-500" />
              </div>
              <div>
                <label htmlFor="cust-phone" className="text-xs text-slate-300 block mb-1">Phone Number</label>
                <input id="cust-phone" type="tel" value={newPhone} onChange={(e) => setNewPhone(e.target.value)} placeholder="e.g. 9825012345" className="w-full bg-background border border-border rounded-xl px-3.5 py-2 text-xs font-mono text-white focus:outline-none focus:border-saffron-500" />
              </div>
              <div>
                <label htmlFor="cust-limit" className="text-xs text-slate-300 block mb-1">Credit Limit (₹)</label>
                <input id="cust-limit" type="number" min="0" value={newLimit} onChange={(e) => setNewLimit(e.target.value)} className="w-full bg-background border border-border rounded-xl px-3.5 py-2 text-xs font-mono text-white focus:outline-none focus:border-saffron-500" />
              </div>
              <div>
                <label htmlFor="cust-address" className="text-xs text-slate-300 block mb-1">Address (optional)</label>
                <input id="cust-address" type="text" value={newAddress} onChange={(e) => setNewAddress(e.target.value)} placeholder="Station Road, Ahmedabad" className="w-full bg-background border border-border rounded-xl px-3.5 py-2 text-xs text-white focus:outline-none focus:border-saffron-500" />
              </div>
              <div className="pt-2 flex items-center gap-2">
                <button disabled={adding} onClick={handleCreateCustomer} className="flex-1 py-2.5 rounded-xl bg-saffron-500 hover:bg-saffron-600 disabled:opacity-50 text-slate-950 font-bold text-xs">
                  {adding ? 'Saving…' : 'Create Khata Account'}
                </button>
                <button onClick={closeAddModal} className="px-4 py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-300 text-xs font-semibold border border-border">
                  Cancel
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

    </div>
  );
};
