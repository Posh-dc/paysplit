import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useEffect } from 'react'
import { AccountSettings, Settings, Verification } from './Account.jsx'
import { Auth, CheckEmail, ConfirmEmail, Landing, Welcome } from './Auth.jsx'
import { RequireAdmin, AdminOverview, AdminSettings, AdminUser, AdminUsers } from './Admin.jsx'
import { Analytics, Dashboard } from './Dashboard.jsx'
import { DestinationDetail, DestinationForm, Destinations, WalletActivity } from './Destinations.jsx'
import { FlutterwaveReturn } from './FlutterwaveReturn.jsx'
import { ApiRunNow, RuleDetail, RuleForm, Rules, RunSplit, SplitRunDetail } from './Rules.jsx'
import { CustomerLayout, DemoProvider, Empty, Notifications, SessionProvider, useCustomerSession } from './shared.jsx'
import { TransactionReceipt, Transactions } from './Transactions.jsx'
import { MobileSplash } from './CustomerOverlays.jsx'
import '@fontsource-variable/inter/wght.css'
import './styles.css'

function RequireCustomer() {
  const { loading, signedIn } = useCustomerSession()
  const { pathname, search, hash } = useLocation()
  if (loading) return <main className="page"><p role="status">Checking your session…</p></main>
  if (!signedIn) return <Navigate to="/signin" state={{ next: pathname + search + hash }} replace/>
  return <CustomerLayout/>
}

function App() {
  const { pathname, search } = useLocation()
  const ruleDestination = new URLSearchParams(search).get('destination') ?? ''
  useEffect(() => { window.scrollTo(0, 0) }, [pathname])
  return <Routes>
    <Route path="/" element={<Landing/>}/>
    <Route path="/signin" element={<Auth key="signin"/>}/>
    <Route path="/splash" element={<MobileSplash/>}/>
    <Route path="/landing" element={<Landing/>}/>
    <Route path="/signup" element={<Auth key="signup" stage="signup"/>}/>
    <Route path="/check-email" element={<CheckEmail/>}/>
    <Route path="/auth/confirm" element={<ConfirmEmail/>}/>
    <Route path="/verify-email" element={<Auth key="verify" stage="verify"/>}/>
    <Route path="/forgot-password" element={<Auth key="forgot" stage="forgot"/>}/>
    <Route path="/reset-password" element={<Auth key="reset" stage="reset"/>}/>
    <Route path="/admin/signin" element={<Auth key="admin" stage="admin"/>}/>
    <Route element={<RequireCustomer/>}>
      <Route path="/payments/flutterwave/return" element={<FlutterwaveReturn/>}/>
      <Route path="/dashboard" element={<Dashboard/>}/>
      <Route path="/notifications" element={<Notifications/>}/>
      <Route path="/setup" element={<Dashboard setup/>}/>
      <Route path="/welcome" element={<Welcome/>}/>
      <Route path="/analytics" element={<Analytics/>}/>
      <Route path="/destinations" element={<Destinations/>}/>
      <Route path="/destinations/activity" element={<WalletActivity key="all"/>}/>
      <Route path="/destinations/:id/activity" element={<WalletActivity key={pathname}/>}/>
      <Route path="/destinations/wallets/new" element={<DestinationForm key="wallet" type="wallet"/>}/>
      <Route path="/destinations/beneficiaries/new" element={<DestinationForm key="beneficiary" type="beneficiary"/>}/>
      <Route path="/destinations/:id" element={<DestinationDetail/>}/>
      <Route path="/destinations/:id/edit" element={<DestinationForm key={pathname} edit/>}/>
      <Route path="/rules" element={<Rules/>}/>
      <Route path="/rules/new" element={<RuleForm key={'new:' + ruleDestination}/>}/>
      <Route path="/rules/:id" element={<RuleDetail/>}/>
      <Route path="/rules/:id/edit" element={<RuleForm key={pathname} edit/>}/>
      <Route path="/rules/run" element={<RunSplit/>}/>
      <Route path="/rules/execute" element={<ApiRunNow/>}/>
      <Route path="/rules/history/:id" element={<SplitRunDetail/>}/>
      <Route path="/transactions" element={<Transactions/>}>
        <Route path=":id" element={<TransactionReceipt/>}/>
        <Route path=":id/receipt" element={<TransactionReceipt/>}/>
      </Route>
      <Route path="/verification" element={<Verification/>}/>
      <Route path="/settings" element={<Settings/>}/>
      <Route path="/settings/:section" element={<AccountSettings key={pathname}/>}/>
    </Route>
    <Route path="/admin" element={<RequireAdmin/>}>
      <Route index element={<AdminOverview/>}/>
      <Route path="users" element={<AdminUsers/>}/>
      <Route path="users/:id" element={<AdminUser key={pathname}/>}/>
      <Route path="settings" element={<AdminSettings/>}/>
    </Route>
    <Route path="*" element={<main className="page"><Empty title="Page unavailable"><Link to="/">Go to homepage</Link></Empty></main>}/>
  </Routes>
}
createRoot(document.getElementById('root')).render(<BrowserRouter><DemoProvider><SessionProvider><App/></SessionProvider></DemoProvider></BrowserRouter>)
