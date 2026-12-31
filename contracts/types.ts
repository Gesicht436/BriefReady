export type Category = "deliverable" | "feature" | "constraint" | "date" | "responsibility";
export type Status = "confirmed" | "unclear" | "missing";

export interface Point {
  id: string;
  category: Category;
  text: string;
  status: Status;        // set by the backend gate only
  reason: string;        // why the gate chose this status
  quote: string | null;  // exact words from the request
}

export interface Card {
  id: string;
  point_id: string;
  question: string;
  options: string[];
  approved: boolean;
}

export interface Brief {
  id: string;
  request_text: string;
  points: Point[];
  cards: Card[];
  answers: Record<string, string>;
}

export interface CreateBriefResponse {
  brief: Brief;
  owner_token: string;
}

export interface ClientCardsResponse {
  brief_id: string;
  cards: Card[];
}

export interface UpdateBriefPayload {
  points?: Array<Pick<Point, "id" | "category" | "text" | "quote">>;
  approved_card_ids?: string[];
}
