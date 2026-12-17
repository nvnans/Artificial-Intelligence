export type ReviewInput = {
  review_id: string
  text: string
}

export type InsightRequest = {
  product_id: string
  reviews: ReviewInput[]
}

export type Theme = {
  name: string
  supporting_review_ids: string[]
}

export type InsightResponse = {
  product_id: string
  summary_status: string
  themes: Theme[]
}

export type RequestState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'success'; data: InsightResponse }
  | { status: 'error'; message: string }
