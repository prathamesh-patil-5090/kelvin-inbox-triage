export type Route =
  | 'URGENT_ESCALATE'
  | 'NEEDS_HUMAN_ACTION'
  | 'AUTO_DRAFT_READY'
  | 'IGNORE_OR_REROUTE'

export type TicketRecord = {
  ticket: string
  product: string | null
  status: string | null
  visit_date: string | null
  slot: string | null
}

export type TriageMessage = {
  id: string
  received: string
  subject: string
  body: string
  route: Route
  category: string
  reason: string
  draft_reply: string | null
  extracted: {
    tickets: string[]
    malformed_tickets: string[]
    order_ids: string[]
  }
  pii_redacted: string[]
  ticket: TicketRecord | null
  lookup_note: string | null
  action: {
    type: string
    label: string
    owner: string
  }
  language: string
  repeat_contact: boolean
}

export type TriageReport = {
  export_snapshot_time: string
  export_snapshot_label: string
  summary: {
    total_messages: number
    URGENT_ESCALATE: number
    NEEDS_HUMAN_ACTION: number
    AUTO_DRAFT_READY: number
    IGNORE_OR_REROUTE: number
  }
  messages: TriageMessage[]
  tickets: TicketRecord[]
}

export type ClientInbox = {
  open_tickets_export: {
    exported_at: string
    tickets: TicketRecord[]
  }
}

export type FilterKey = 'ALL' | Route
