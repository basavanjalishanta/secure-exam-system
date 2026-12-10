import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE || "/api",
  // Question generation runs a local LLM sequentially per pattern slot -
  // a full 20-question paper can take several minutes on CPU-only hardware.
  timeout: 1800000, // 30 minutes
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (r) => r,
  (error) => {
    if (error.response?.status === 401 && !location.pathname.startsWith("/login")) {
      localStorage.removeItem("token");
      localStorage.removeItem("user");
      location.href = "/login";
    }
    return Promise.reject(error);
  },
);

export default api;

export function getApiErrorMessage(error: unknown, fallback: string): string {
  if (!axios.isAxiosError(error)) return fallback;
  if (!error.response) {
    return "Cannot reach the server. Please check that the backend is running.";
  }

  const data: unknown = error.response.data;
  if (
    typeof data === "object" &&
    data !== null &&
    "error" in data &&
    typeof data.error === "string"
  ) {
    return data.error;
  }
  if (error.response.status >= 500) {
    return `Server error (${error.response.status}). Please try again or check the backend.`;
  }
  return fallback;
}

// ---- typed helpers ----
export interface User {
  id: string;
  name: string;
  email: string;
  role: "admin" | "lecturer";
  active?: boolean;
  created_at?: string;
}

export interface Subject {
  id: string;
  name: string;
  code: string;
  semester: number;
  units: { unit: number; title: string }[];
  selected_pattern?: Pattern;
  pattern_analysis?: any;
  counts?: Record<string, number>;
}

export interface PatternSection {
  section: string;
  count: number;
  marks_each: number;
  total: number;
}
export interface Pattern {
  name: string;
  sections: PatternSection[];
  total_marks: number;
  format?: string;
  units?: number;
  sub_parts?: number[];
  marks_per_question?: number;
}

export interface Question {
  id?: string;
  index?: number;
  section?: string;
  question: string;
  unit: number;
  topic: string;
  marks: number;
  difficulty: string;
  bloom_level: string;
  question_type: string;
  full_question_num?: number;
  sub_part?: string;
  is_or?: boolean;
  bl?: number;
  bl_manual?: boolean;
  co?: number | string;
  po?: number | string;
  pso?: number | string;
  source?: string[];
  source_context?: string;
  similarity_score?: number;
  duplicate?: boolean;
  matched_question?: string | null;
  answer?: string;
  answer_scheme?: {
    expected_answer: string;
    points: { point: string; marks: number; partial_credit?: string; alternatives?: string[] }[];
    total_marks: number;
  };
  teacher_scheme?: string;
  answer_support?: number;
  answer_sources?: string[];
}

export function questionPaperNumber(question: Question, index: number): string {
  const subPart = question.sub_part?.trim().replace(/[()]/g, "");
  const number =
    question.full_question_num != null
      ? `Q${String(question.full_question_num).padStart(2, "0")}`
      : `Q${(question.index ?? index) + 1}`;
  return subPart ? `${number}(${subPart})` : number;
}

export const authApi = {
  login: (email: string, password: string) =>
    api.post("/auth/login", { email, password }),
  verifyOtp: (email: string, otp: string) =>
    api.post("/auth/verify-otp", { email, otp }),
  register: (name: string, email: string, password: string) =>
    api.post("/auth/register", { name, email, password }),
  me: () => api.get("/auth/me"),
  logout: () => api.post("/auth/logout"),
};

export const customPatternApi = {
  list: () => api.get("/pattern/custom"),
  create: (data: any) => api.post("/pattern/custom", data),
  get: (id: string) => api.get(`/pattern/custom/${id}`),
  update: (id: string, data: any) => api.put(`/pattern/custom/${id}`, data),
  delete: (id: string) => api.delete(`/pattern/custom/${id}`),
  duplicate: (id: string) => api.post(`/pattern/custom/${id}/duplicate`),
};

export const paperApi = {
  generateAnswerKey: (paperId: string, questions: Question[]) =>
    api.post(`/papers/${paperId}/answer-key`, { questions }),
};
