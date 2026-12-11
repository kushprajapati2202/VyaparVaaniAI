import React, { useState, useEffect, useCallback } from 'react';
import { Navigation } from './components/Navigation';
import { VoiceCommandCenter } from './features/voice/VoiceCommandCenter';
import { Dashboard } from './features/dashboard/Dashboard';
import { OrdersPage } from './features/orders/OrdersPage';
import { InventoryPage } from './features/inventory/InventoryPage';
import { CustomersPage } from './features/customers/CustomersPage';
import { ApprovalCenter } from './features/approvals/ApprovalCenter';
import { AnalyticsPage } from './features/analytics/AnalyticsPage';
import { api } from './services/api';
import { DailyMetrics, Order, Product, Customer, Approval } from './types';

export function App() {
  const [activeTab, setActiveTab] = useState<string>('voice');
  const [currentLanguage, setCurrentLanguage] = useState<string>('gu-IN');
  const [metrics, setMetrics] = useState<DailyMetrics | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [inventory, setInventory] = useState<Product[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [loading, setLoading] = useState<boolean>(true);

  const [voiceMode, setVoiceMode] = useState<string>('connecting');

  // Stable identity: the voice screen's WebSocket must not be torn down by the 5 s data poll.
  const loadData = useCallback(async () => {
    try {
      const [m, o, inv, c, apprs] = await Promise.all([
        api.getDailyMetrics().catch(() => null),
        api.getOrders().catch(() => []),
        api.getInventory().catch(() => []),
        api.getCustomers().catch(() => []),
        api.getApprovals().catch(() => [])
      ]);
      if (m) setMetrics(m);
      setOrders(o);
      setInventory(inv);
      setCustomers(c);
      setApprovals(apprs);
    } catch (e) {
      console.warn('Initial data load warning:', e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
    const interval = setInterval(() => {
      if (!document.hidden) loadData();
    }, 5000);
    const onVisible = () => {
      if (!document.hidden) loadData();
    };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      clearInterval(interval);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [loadData]);

  const pendingApprovalsCount = approvals.filter((a) => a.status === 'PENDING').length;

  return (
    <div className="min-h-screen bg-background text-slate-100 flex flex-col font-sans">
      <Navigation
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        pendingApprovalsCount={pendingApprovalsCount}
        currentLanguage={currentLanguage}
        setCurrentLanguage={setCurrentLanguage}
        voiceMode={voiceMode}
      />

      <main className="flex-1 pb-24 md:pb-12">
        {/* Kept mounted on every tab: the counter's live session, pending bill and the owner's
            spoken approval must survive a quick look at Approvals or the Khata. */}
        <div hidden={activeTab !== 'voice'}>
          <VoiceCommandCenter
            currentLanguage={currentLanguage}
            onRefreshData={loadData}
            onModeChange={setVoiceMode}
          />
        </div>
        {activeTab === 'dashboard' && (
          <Dashboard
            metrics={metrics}
            orders={orders}
            inventory={inventory}
            loading={loading}
            onNavigateTab={setActiveTab}
          />
        )}
        {activeTab === 'orders' && <OrdersPage orders={orders} loading={loading} />}
        {activeTab === 'inventory' && <InventoryPage inventory={inventory} loading={loading} onRefresh={loadData} />}
        {activeTab === 'customers' && <CustomersPage customers={customers} loading={loading} onRefresh={loadData} />}
        {activeTab === 'approvals' && (
          <ApprovalCenter approvals={approvals} onRefresh={loadData} />
        )}
        {activeTab === 'analytics' && <AnalyticsPage metrics={metrics} />}
      </main>
    </div>
  );
}

export default App;
