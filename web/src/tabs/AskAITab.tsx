import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "../lib/api";
import { Send, Bot, User, Loader2, AlertCircle } from "lucide-react";

type Role = "user" | "assistant";
interface Message { role: Role; content: string }

interface UsageInfo {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  cost_usd: number;
  token_cap: number;
  cap_enabled: boolean;
  remaining: number | null;
  over_cap: boolean;
}

interface ChatResponse { reply: string; usage: UsageInfo }

async function sendChat(
  message: string,
  history: Message[],
): Promise<ChatResponse> {
  const { data } = await api.post<ChatResponse>("/ai/chat", { message, history });
  return data;
}

async function fetchUsage(): Promise<UsageInfo> {
  const { data } = await api.get<UsageInfo>("/ai/usage");
  return data;
}

/** Compact "12,400 / 500,000 tokens this month · $0.04" footer. */
function UsageFooter({ usage }: { usage: UsageInfo }) {
  const pct = usage.cap_enabled && usage.token_cap > 0
    ? Math.min(100, (usage.total_tokens / usage.token_cap) * 100)
    : 0;
  const near = pct >= 80;
  return (
    <div className="text-xs text-muted flex items-center gap-2 mb-2 px-1">
      <span className="tabular-nums">
        {usage.total_tokens.toLocaleString()}
        {usage.cap_enabled && ` / ${usage.token_cap.toLocaleString()}`} tokens this month
      </span>
      <span aria-hidden>·</span>
      <span className="tabular-nums">${usage.cost_usd.toFixed(4)}</span>
      {usage.cap_enabled && (
        <span
          className="ml-auto h-1.5 w-24 rounded-full bg-border overflow-hidden"
          role="progressbar"
          aria-valuenow={Math.round(pct)}
          aria-label="Monthly token usage"
        >
          <span
            className={`block h-full ${near ? "bg-danger" : "bg-accent"}`}
            style={{ width: `${pct}%` }}
          />
        </span>
      )}
    </div>
  );
}

function MessageBubble({ msg }: { msg: Message }) {
  const isUser = msg.role === "user";
  return (
    <div className={`flex gap-3 ${isUser ? "flex-row-reverse" : ""}`}>
      <div
        className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${
          isUser ? "bg-accent text-white" : "bg-panel border border-border"
        }`}
      >
        {isUser
          ? <User className="w-4 h-4" aria-hidden />
          : <Bot className="w-4 h-4 text-accent" aria-hidden />}
      </div>
      <div
        className={`max-w-[80%] rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
          isUser
            ? "bg-accent text-white rounded-tr-sm"
            : "bg-panel border border-border rounded-tl-sm"
        }`}
      >
        {msg.content}
      </div>
    </div>
  );
}

const STARTERS = [
  "Where am I spending the most this month?",
  "How does my spending compare to last month?",
  "What are my top recurring expenses?",
  "Am I saving enough based on my income?",
];

export default function AskAITab() {
  const [history, setHistory] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [usage, setUsage] = useState<UsageInfo | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  // Load current-month usage on mount so the footer shows before any chat.
  useEffect(() => {
    fetchUsage().then(setUsage).catch(() => {});
  }, []);

  const mutation = useMutation({
    mutationFn: ({ message, history }: { message: string; history: Message[] }) =>
      sendChat(message, history),
    onSuccess: (res, { message, history }) => {
      const updated: Message[] = [
        ...history,
        { role: "user", content: message },
        { role: "assistant", content: res.reply },
      ];
      setHistory(updated);
      setUsage(res.usage);
      setTimeout(() => bottomRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
    },
  });

  function submit(text: string) {
    const trimmed = text.trim();
    if (!trimmed || mutation.isPending) return;
    setInput("");
    mutation.mutate({ message: trimmed, history });
  }

  const empty = history.length === 0 && !mutation.isPending;

  return (
    <div className="flex flex-col h-[calc(100vh-10rem)] max-w-3xl mx-auto">
      {/* Messages */}
      <div className="flex-1 overflow-y-auto space-y-4 pb-4">
        {empty ? (
          <div className="flex flex-col items-center justify-center h-full gap-6 text-center">
            <div className="w-16 h-16 rounded-2xl bg-accent/10 flex items-center justify-center">
              <Bot className="w-8 h-8 text-accent" aria-hidden />
            </div>
            <div>
              <h2 className="text-xl font-semibold">Ask about your finances</h2>
              <p className="text-muted text-sm mt-1">
                Claude has read your Gold-layer data and is ready to help.
              </p>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 w-full max-w-lg">
              {STARTERS.map((s) => (
                <button
                  key={s}
                  onClick={() => submit(s)}
                  className="panel text-left text-sm hover:border-accent hover:shadow-md transition-all duration-150 hover:-translate-y-0.5"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <>
            {history.map((msg, i) => (
              <MessageBubble key={i} msg={msg} />
            ))}
            {mutation.isPending && (
              <div className="flex gap-3">
                <div className="w-8 h-8 rounded-full bg-panel border border-border flex items-center justify-center shrink-0">
                  <Bot className="w-4 h-4 text-accent" aria-hidden />
                </div>
                <div className="bg-panel border border-border rounded-2xl rounded-tl-sm px-4 py-3 flex items-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin text-muted" aria-hidden />
                  <span className="text-sm text-muted">Thinking…</span>
                </div>
              </div>
            )}
            {mutation.isError && (
              <div className="flex items-start gap-2 text-danger text-sm px-2">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden />
                <span>
                  {(mutation.error as any)?.response?.data?.detail ?? "Something went wrong. Try again."}
                </span>
              </div>
            )}
            <div ref={bottomRef} />
          </>
        )}
      </div>

      {/* Input */}
      <div className="border-t border-border pt-4">
        {usage && <UsageFooter usage={usage} />}
        <form
          onSubmit={(e) => { e.preventDefault(); submit(input); }}
          className="flex gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask anything about your spending…"
            disabled={mutation.isPending}
            className="flex-1 bg-panel border border-border rounded-xl px-4 py-2.5 text-sm placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={!input.trim() || mutation.isPending}
            aria-label="Send"
            className="btn-primary px-4 py-2.5 rounded-xl disabled:opacity-40 disabled:cursor-not-allowed"
          >
            {mutation.isPending
              ? <Loader2 className="w-4 h-4 animate-spin" aria-hidden />
              : <Send className="w-4 h-4" aria-hidden />}
          </button>
        </form>
      </div>
    </div>
  );
}
