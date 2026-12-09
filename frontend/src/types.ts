export type ItemType = "lost" | "found";
export type ReportType = "LOST" | "FOUND";
export type ItemStatus = "open" | "matched" | "verified" | "recovered";
export type LogLevel = "info" | "success" | "warning" | "error";
export type VerifyOutcome = "ASKING" | "VERIFIED" | "REJECTED" | "LOCKED";
export type CampusZone =
  | "Main Library"
  | "Cafeteria"
  | "Lecture Block A"
  | "Sports Complex"
  | "Admin Block";

export interface PublicExtraction {
  item_category: string;
  primary_colors: string[];
  brand_or_model: string;
  distinctive_marks: string[];
  redacted_public_summary: string;
}

export interface PublicItem {
  id: string;
  type: ItemType;
  report_type: ReportType;
  title: string;
  zone: string;
  timestamp: string;
  image_data_url: string | null;
  is_blurred: boolean;
  is_sample: boolean;
  status: ItemStatus;
  extraction: PublicExtraction;
  sealed_clues_count: number;
}

export interface ItemCreatePayload {
  report_type: ReportType;
  type?: ItemType;
  title: string;
  description: string;
  zone: CampusZone;
  timestamp: string;
  image_data_url: string | null;
}

export interface MatchPair {
  id: string;
  lost_item_id: string;
  found_item_id: string;
  confidence_score: number;
  vector_similarity: number;
  zone_proximity_score: number;
  zone_proximity_label: string;
  causal_time_valid: boolean;
  matching_attributes: string[];
  reasoning: string;
}

export interface AgentLogEntry {
  id: number;
  agent: string;
  level: LogLevel;
  action: string;
  reasoning: string;
  metadata: string | null;
  timestamp: string;
}

export interface WorkspaceBootstrapResponse {
  items: PublicItem[];
  matches: MatchPair[];
  logs: AgentLogEntry[];
}

export interface ItemCreateResponse {
  item: PublicItem;
  matches: MatchPair[];
  logs: AgentLogEntry[];
}

export interface MatchTriggerResponse {
  matches: MatchPair[];
  rejected: Array<{
    lost_item_id: string;
    found_item_id: string;
    reason: string;
    causal_time_valid: boolean;
  }>;
  summary_reasoning: string;
  llm_calls_made: number;
  logs: AgentLogEntry[];
}

export interface ChatMessage {
  sender: "agent" | "user";
  text: string;
  timestamp?: string;
}

export interface VerificationStartResponse {
  session_id: string;
  item_id: string;
  outcome: VerifyOutcome;
  history: ChatMessage[];
  failed_attempts: number;
  max_attempts: number;
  is_locked: boolean;
}

export interface SimulatedNotification {
  channel: "Email" | "WhatsApp";
  recipient: string;
  message: string;
  sent_at: string;
}

export interface VerificationSubmitResponse {
  session_id: string;
  item_id: string;
  outcome: VerifyOutcome;
  agent_message: string;
  clues_matched_count: number;
  failed_attempts: number;
  max_attempts: number;
  is_locked: boolean;
  history: ChatMessage[];
  recovery_pin: string | null;
  recovery_qr_data_url: string | null;
  pickup_location: string | null;
  unblurred_image_data_url: string | null;
  notifications: SimulatedNotification[];
}

export interface HealthResponse {
  status: string;
  gemini_configured: boolean;
}

export type StudentYear = "1st Year" | "2nd Year" | "3rd Year" | "4th Year";

export interface StudentProfile {
  full_name: string;
  email: string;
  roll_number: string;
  student_class: string;
  year: StudentYear;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  student: StudentProfile;
}

export interface RegisterPayload {
  full_name: string;
  email: string;
  roll_number: string;
  student_class: string;
  year: StudentYear;
  password: string;
}

export interface LoginPayload {
  identifier: string;
  password: string;
}

export interface ForgotEmailPayload {
  roll_number: string;
  full_name: string;
}

export interface ForgotEmailResponse {
  roll_number: string;
  masked_email: string;
  message: string;
}

export interface ForgotPasswordRequestPayload {
  identifier: string;
}

export interface ForgotPasswordRequestResponse {
  message: string;
  masked_email: string;
  expires_in_minutes: number;
  delivery_mode: "smtp" | "dev_preview";
  dev_reset_code: string | null;
}

export interface ForgotPasswordResetPayload {
  identifier: string;
  reset_code: string;
  new_password: string;
}

export interface ForgotPasswordResetResponse {
  message: string;
}
