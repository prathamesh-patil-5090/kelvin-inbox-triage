import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  ShieldAlert,
} from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import type {
  ClientInbox,
  FilterKey,
  Route,
  TicketRecord,
  TriageMessage,
  TriageReport,
} from './types'

const SIDEBAR_STORAGE_KEY = 'kelvin.ops.sidebarCollapsed'
const MOBILE_QUERY = '(max-width: 767px)'
const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? ''

const ROUTE_STYLES: Record<
  Route,
  { badge: string; label: string; short: string }
> = {
  URGENT_ESCALATE: {
    badge: 'bg-rose-50 text-rose-600',
    label: 'Urgent Escalate',
    short: 'Urgent',
  },
  NEEDS_HUMAN_ACTION: {
    badge: 'bg-amber-50 text-amber-600',
    label: 'Needs Human Action',
    short: 'Human',
  },
  AUTO_DRAFT_READY: {
    badge: 'bg-emerald-50 text-emerald-600',
    label: 'Auto-Draft Ready',
    short: 'Draft',
  },
  IGNORE_OR_REROUTE: {
    badge: 'bg-slate-100 text-slate-500',
    label: 'Ignore / Reroute',
    short: 'Reroute',
  },
}

const CATEGORY_LABELS: Record<string, string> = {
  safety_hazard: 'Safety hazard',
  technician_misconduct: 'Technician misconduct',
  repeat_failure_legal: 'Repeat failure / legal threat',
  refund_oms_lookup: 'OMS refund lookup',
  same_day_visit_dispatch: 'Same-day visit / dispatch',
  kyc_documents: 'KYC documents',
  cancellation_crm_write: 'Cancellation / CRM write',
  malformed_ticket_id: 'Malformed ticket ID',
  ticket_missing_from_export: 'Ticket missing from export',
  unassigned_dispatch: 'Unassigned / dispatch',
  scheduled_status: 'Scheduled visit status',
  awaiting_part: 'Awaiting spare part',
  new_installation: 'New installation inquiry',
  vendor_invoice: 'Vendor invoice',
  cold_sales: 'Cold sales pitch',
}

function readCollapsedState(): boolean {
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'true'
  } catch {
    return false
  }
}

function formatTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleTimeString('en-IN', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: 'Asia/Kolkata',
  })
}

function formatReceived(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: 'Asia/Kolkata',
  })
}

function identifierPill(message: TriageMessage): string | null {
  return (
    message.extracted.tickets[0] ||
    message.extracted.malformed_tickets[0] ||
    message.extracted.order_ids[0] ||
    null
  )
}

function scheduledWindow(ticket: TicketRecord): string {
  if (ticket.visit_date && ticket.slot) return `${ticket.visit_date} ${ticket.slot}`
  if (ticket.visit_date) return ticket.visit_date
  return '—'
}

function lookupTicket(
  message: TriageMessage,
  ticketsById: Map<string, TicketRecord>,
): TicketRecord | null {
  const ticketId = message.extracted.tickets[0]
  if (!ticketId) return message.ticket
  return ticketsById.get(ticketId) ?? message.ticket
}

export default function App() {
  const [report, setReport] = useState<TriageReport | null>(null)
  const [inbox, setInbox] = useState<ClientInbox | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<FilterKey>('ALL')
  const [query, setQuery] = useState('')
  const [selectedId, setSelectedId] = useState<string>('m01')
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  const [approved, setApproved] = useState<Record<string, boolean>>({})
  const [actioned, setActioned] = useState<Record<string, boolean>>({})
  const [sidebarCollapsed, setSidebarCollapsed] = useState(readCollapsedState)
  const [isMobile, setIsMobile] = useState(() =>
    typeof window !== 'undefined' ? window.matchMedia(MOBILE_QUERY).matches : false,
  )
  const [mobileDetailOpen, setMobileDetailOpen] = useState(false)

  useEffect(() => {
    const media = window.matchMedia(MOBILE_QUERY)
    const onChange = () => setIsMobile(media.matches)
    onChange()
    media.addEventListener('change', onChange)
    return () => media.removeEventListener('change', onChange)
  }, [])

  useEffect(() => {
    try {
      window.localStorage.setItem(SIDEBAR_STORAGE_KEY, String(sidebarCollapsed))
    } catch {
      // Ignore private-mode storage failures.
    }
  }, [sidebarCollapsed])

  useEffect(() => {
    let cancelled = false
    const reportUrl = API_BASE ? `${API_BASE}/api/triage` : '/triage_report.json'
    const inboxUrl = API_BASE ? `${API_BASE}/api/inbox` : '/client-inbox.json'
    Promise.all([
      fetch(reportUrl).then((response) => {
        if (!response.ok) throw new Error('Could not load triage report')
        return response.json() as Promise<TriageReport>
      }),
      fetch(inboxUrl).then((response) => {
        if (!response.ok) throw new Error('Could not load client inbox')
        return response.json() as Promise<ClientInbox>
      }),
    ])
      .then(([nextReport, nextInbox]) => {
        if (cancelled) return
        setReport(nextReport)
        setInbox(nextInbox)
        const initialDrafts: Record<string, string> = {}
        for (const message of nextReport.messages) {
          if (message.draft_reply) initialDrafts[message.id] = message.draft_reply
        }
        setDrafts(initialDrafts)
        setSelectedId(nextReport.messages[0]?.id ?? 'm01')
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load triage data')
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  const ticketsById = useMemo(() => {
    const map = new Map<string, TicketRecord>()
    const rows = inbox?.open_tickets_export.tickets ?? report?.tickets ?? []
    for (const ticket of rows) map.set(ticket.ticket, ticket)
    return map
  }, [inbox, report])

  const visibleMessages = useMemo(() => {
    if (!report) return []
    const needle = query.trim().toLowerCase()
    return report.messages.filter((message) => {
      if (filter !== 'ALL' && message.route !== filter) return false
      if (!needle) return true
      const haystack = [
        message.id,
        message.subject,
        message.body,
        message.reason,
        identifierPill(message) ?? '',
      ]
        .join(' ')
        .toLowerCase()
      return haystack.includes(needle)
    })
  }, [report, filter, query])

  useEffect(() => {
    if (!visibleMessages.length) return
    if (!visibleMessages.some((message) => message.id === selectedId)) {
      setSelectedId(visibleMessages[0].id)
    }
  }, [visibleMessages, selectedId])

  function selectMessage(id: string) {
    setSelectedId(id)
    if (isMobile) setMobileDetailOpen(true)
  }

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      const target = event.target as HTMLElement | null
      const typing =
        target &&
        (target.tagName === 'TEXTAREA' ||
          target.tagName === 'INPUT' ||
          target.isContentEditable)
      if (typing) return
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
      if (!visibleMessages.length) return
      event.preventDefault()
      const index = visibleMessages.findIndex((message) => message.id === selectedId)
      const delta = event.key === 'ArrowDown' ? 1 : -1
      const nextIndex = Math.min(
        visibleMessages.length - 1,
        Math.max(0, (index < 0 ? 0 : index) + delta),
      )
      selectMessage(visibleMessages[nextIndex].id)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [visibleMessages, selectedId, isMobile])

  const selected = report?.messages.find((message) => message.id === selectedId) ?? null
  const selectedTicket = selected ? lookupTicket(selected, ticketsById) : null
  const showQueue = isMobile ? !mobileDetailOpen : !sidebarCollapsed
  const showDetail = isMobile ? mobileDetailOpen : true
  const showCollapsedRail = !isMobile && sidebarCollapsed

  if (error) {
    return (
      <div className="h-dvh w-screen overflow-hidden flex items-center justify-center bg-slate-50 text-slate-900 font-sans antialiased px-4">
        <div className="max-w-md rounded-xl border border-rose-200 bg-white p-6 text-sm text-rose-700">
          {error}. Run <span className="font-mono">python -m src.run</span> and restart the dashboard.
        </div>
      </div>
    )
  }

  if (!report) {
    return (
      <div className="h-dvh w-screen overflow-hidden flex items-center justify-center bg-slate-50 text-slate-500 font-sans antialiased">
        Loading Kelvin triage queue…
      </div>
    )
  }

  const summary = report.summary
  const filters: { key: FilterKey; label: string }[] = [
    { key: 'ALL', label: `All (${summary.total_messages})` },
    { key: 'URGENT_ESCALATE', label: `Urgent Escalate (${summary.URGENT_ESCALATE})` },
    { key: 'NEEDS_HUMAN_ACTION', label: `Human Action (${summary.NEEDS_HUMAN_ACTION})` },
    { key: 'AUTO_DRAFT_READY', label: `Auto-Draft Ready (${summary.AUTO_DRAFT_READY})` },
    { key: 'IGNORE_OR_REROUTE', label: `Reroute/Spam (${summary.IGNORE_OR_REROUTE})` },
  ]

  return (
    <div className="h-dvh w-screen overflow-hidden flex flex-col bg-slate-50 text-slate-900 font-sans antialiased">
      <header className="shrink-0 border-b border-slate-200 bg-white px-3 py-2 sm:px-6 sm:py-0 sm:h-14 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2 sm:gap-3 min-w-0">
          <img
            src="/logo.svg"
            alt="Kelvin Ops Triage"
            className="h-8 w-8 shrink-0 rounded-lg"
          />
          <div className="shrink-0 text-sm font-semibold text-slate-900">Kelvin Ops Triage</div>
          <span className="hidden lg:inline-flex shrink-0 rounded-full bg-slate-100 px-2.5 py-0.5 text-[11px] font-medium text-slate-600">
            Snapshot: 11 Dec 2026, 07:00 IST
          </span>
        </div>
        <nav className="flex items-center gap-1 min-w-0 overflow-x-auto pb-0.5 sm:pb-0">
          {filters.map((item) => {
            const active = filter === item.key
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => setFilter(item.key)}
                className={`shrink-0 rounded-full px-2.5 py-1 text-[11px] font-medium transition-colors ${
                  active
                    ? 'bg-slate-900 text-white'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {item.label}
              </button>
            )
          })}
        </nav>
      </header>

      <main className="flex-1 min-h-0 flex">
        {showCollapsedRail ? (
          <aside className="hidden md:flex w-12 shrink-0 border-r border-slate-200 bg-white flex-col items-center py-3">
            <button
              type="button"
              onClick={() => setSidebarCollapsed(false)}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-50"
              aria-label="Expand message queue"
              title="Expand message queue"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>
          </aside>
        ) : null}

        {showQueue ? (
          <section
            className={`border-r border-slate-200 bg-white flex flex-col min-h-0 min-w-0 ${
              isMobile ? 'w-full' : 'w-[42%] lg:w-5/12'
            }`}
          >
            <div className="h-12 shrink-0 px-3 sm:px-4 border-b border-slate-100 flex items-center gap-2">
              <Search className="h-4 w-4 shrink-0 text-slate-400" />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search ID, ticket, subject…"
                className="min-w-0 flex-1 bg-transparent text-sm text-slate-800 outline-none placeholder:text-slate-400"
              />
              <span className="shrink-0 text-[11px] text-slate-400">{visibleMessages.length} shown</span>
              {!isMobile ? (
                <button
                  type="button"
                  onClick={() => setSidebarCollapsed(true)}
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-slate-500 hover:bg-slate-100"
                  aria-label="Collapse message queue"
                  title="Collapse message queue"
                >
                  <PanelLeftClose className="h-4 w-4" />
                </button>
              ) : null}
            </div>
            <div className="flex-1 overflow-y-auto divide-y divide-slate-100">
              {visibleMessages.map((message) => {
                const selectedRow = message.id === selectedId
                const pill = identifierPill(message)
                const routeStyle = ROUTE_STYLES[message.route]
                return (
                  <button
                    key={message.id}
                    type="button"
                    onClick={() => selectMessage(message.id)}
                    className={`w-full min-w-0 px-3 sm:px-4 py-3 text-left cursor-pointer hover:bg-slate-50 transition-colors ${
                      selectedRow ? 'bg-slate-50' : 'bg-white'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="text-xs font-mono text-slate-400 shrink-0">{message.id}</span>
                        {pill ? (
                          <span className="font-mono text-xs bg-slate-100 px-1.5 py-0.5 rounded shrink-0">
                            {pill}
                          </span>
                        ) : null}
                        <span className="truncate font-medium text-sm text-slate-900 min-w-0">
                          {message.subject}
                        </span>
                      </div>
                      <span className="text-xs text-slate-400 shrink-0">{formatTime(message.received)}</span>
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2">
                      <span className="truncate text-xs text-slate-500 min-w-0 flex-1">{message.body}</span>
                      <div className="flex items-center gap-1 shrink-0">
                        {message.pii_redacted.length > 0 ? (
                          <span className="shrink-0 text-[11px] font-medium px-2 py-0.5 rounded-full bg-amber-50 text-amber-700">
                            PII MASKED
                          </span>
                        ) : null}
                        <span
                          className={`shrink-0 text-[11px] font-medium px-2 py-0.5 rounded-full ${routeStyle.badge}`}
                        >
                          {routeStyle.short}
                        </span>
                      </div>
                    </div>
                  </button>
                )
              })}
            </div>
          </section>
        ) : null}

        {showDetail ? (
          <section className="bg-slate-50 flex flex-col min-h-0 min-w-0 flex-1">
            {selected ? (
              <div className="flex-1 overflow-y-auto p-3 sm:p-6 space-y-4 sm:space-y-5">
                {isMobile ? (
                  <button
                    type="button"
                    onClick={() => setMobileDetailOpen(false)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700"
                  >
                    <ArrowLeft className="h-4 w-4" />
                    Back to queue
                  </button>
                ) : null}

                <article className="bg-white rounded-xl border border-slate-200 p-4 sm:p-5 shadow-xs">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h2 className="text-base font-semibold text-slate-900 break-words">
                        {selected.subject}
                      </h2>
                      <p className="mt-1 text-xs text-slate-500 break-words">
                        <span className="font-mono">{selected.id}</span>
                        <span className="mx-2 text-slate-300">·</span>
                        {formatReceived(selected.received)} IST
                      </p>
                    </div>
                    {approved[selected.id] ? (
                      <span className="shrink-0 inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                        <Check className="h-3 w-3" />
                        Approved
                      </span>
                    ) : null}
                  </div>
                  {selected.pii_redacted.length > 0 ? (
                    <div className="mt-3 flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
                      <span className="min-w-0 break-words">
                        Sensitive PII (Aadhaar) automatically redacted prior to processing
                      </span>
                    </div>
                  ) : null}
                  <p className="mt-3 text-sm leading-relaxed text-slate-700 whitespace-pre-wrap break-words">
                    {selected.body}
                  </p>
                </article>

                <article className="bg-white rounded-xl border border-slate-200 p-4 sm:p-5 shadow-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`shrink-0 text-[11px] font-medium px-2 py-0.5 rounded-full ${ROUTE_STYLES[selected.route].badge}`}
                    >
                      {ROUTE_STYLES[selected.route].label}
                    </span>
                    <span className="text-xs font-medium text-slate-500">
                      {CATEGORY_LABELS[selected.category] ?? selected.category}
                    </span>
                  </div>
                  <p className="mt-3 text-sm text-slate-700 break-words">{selected.reason}</p>
                  {selectedTicket ? (
                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-4 pt-4 border-t border-slate-100">
                      <KeyValue label="Ticket ID" value={selectedTicket.ticket} />
                      <KeyValue label="Product" value={selectedTicket.product ?? '—'} />
                      <KeyValue label="Status" value={selectedTicket.status ?? '—'} />
                      <KeyValue label="Scheduled Window" value={scheduledWindow(selectedTicket)} />
                    </div>
                  ) : (
                    <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-3 text-xs text-amber-900 mt-4 break-words">
                      {selected.lookup_note ??
                        'No matching ticket exists in the 07:00 IST field-service export. External lookup is required before any factual reply.'}
                    </div>
                  )}
                </article>

                <article className="bg-white rounded-xl border border-slate-200 p-4 sm:p-5 shadow-xs">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-slate-900">
                      {selected.draft_reply ? 'Response Composer' : 'Escalation Action'}
                    </h3>
                    <span className="text-[11px] text-slate-400 truncate">{selected.action.owner}</span>
                  </div>

                  {selected.draft_reply ? (
                    <div className="mt-3 space-y-3">
                      {selected.route === 'URGENT_ESCALATE' ? (
                        <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
                          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                          <span className="min-w-0 break-words">
                            Urgent safety holding draft. Review before any send, then escalate to{' '}
                            {selected.action.owner}.
                          </span>
                        </div>
                      ) : null}
                      <textarea
                        rows={5}
                        value={drafts[selected.id] ?? selected.draft_reply}
                        onChange={(event) =>
                          setDrafts((current) => ({
                            ...current,
                            [selected.id]: event.target.value,
                          }))
                        }
                        className="w-full rounded-lg border border-slate-300 p-3 text-sm leading-relaxed text-slate-800 focus:border-slate-900 focus:outline-none resize-none"
                      />
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            setApproved((current) => ({ ...current, [selected.id]: true }))
                          }
                          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800"
                        >
                          {approved[selected.id] ? <CheckCircle2 className="h-4 w-4" /> : null}
                          Approve & Send Reply
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setDrafts((current) => ({
                              ...current,
                              [selected.id]: selected.draft_reply ?? '',
                            }))
                            setApproved((current) => ({ ...current, [selected.id]: false }))
                          }}
                          className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                        >
                          Reset Draft
                        </button>
                        {selected.route !== 'AUTO_DRAFT_READY' ? (
                          <button
                            type="button"
                            onClick={() =>
                              setActioned((current) => ({ ...current, [selected.id]: true }))
                            }
                            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
                          >
                            {actioned[selected.id] ? 'Flagged' : selected.action.label}
                          </button>
                        ) : null}
                      </div>
                      <p className="text-[11px] text-slate-400">
                        Prototype only — Approve records a local decision and does not send email.
                      </p>
                    </div>
                  ) : (
                    <div className="mt-3 bg-rose-50/60 border border-rose-200 rounded-lg p-4">
                      <p className="text-sm font-medium text-rose-800">
                        Auto-Reply Blocked — Human Action Required
                      </p>
                      <p className="mt-1 text-xs text-rose-700 break-words">
                        {selected.action.owner} must complete this step. No grounded draft is available
                        from the 07:00 IST export.
                      </p>
                      <button
                        type="button"
                        onClick={() =>
                          setActioned((current) => ({ ...current, [selected.id]: true }))
                        }
                        className="mt-3 rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white hover:bg-slate-800"
                      >
                        {actioned[selected.id] ? 'Action recorded' : selected.action.label}
                      </button>
                    </div>
                  )}
                </article>
              </div>
            ) : (
              <div className="flex-1 flex items-center justify-center text-sm text-slate-500 px-4">
                Select a message from the queue.
              </div>
            )}
          </section>
        ) : null}
      </main>
    </div>
  )
}

function KeyValue({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <div className="text-[11px] uppercase tracking-wide text-slate-400">{label}</div>
      <div className="mt-1 font-mono text-xs text-slate-800 break-words">{value}</div>
    </div>
  )
}
