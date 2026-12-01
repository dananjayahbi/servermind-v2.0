export class ServerMindError extends Error {
  readonly code: string;
  readonly status?: number;
  readonly details: Record<string, unknown>;
  readonly retryable: boolean;
  readonly remediation?: string;

  constructor(
    message: string,
    options: {
      code?: string;
      status?: number;
      details?: Record<string, unknown>;
      retryable?: boolean;
      remediation?: string;
    } = {},
  ) {
    super(message);
    this.name = "ServerMindError";
    this.code = options.code ?? "SDK_ERROR";
    this.status = options.status;
    this.details = options.details ?? {};
    this.retryable = options.retryable ?? false;
    this.remediation = options.remediation;
  }
}

export class TransportError extends ServerMindError {
  constructor(message: string) {
    super(message, { code: "TRANSPORT_ERROR", retryable: true });
    this.name = "TransportError";
  }
}

const ERROR_TYPES: Record<string, typeof ServerMindError> = {
  UNAUTHORIZED: ServerMindError,
  AGENT_KEY_INVALID: ServerMindError,
  FORBIDDEN: ServerMindError,
  TOOL_NOT_ALLOWED: ServerMindError,
  NOT_FOUND: ServerMindError,
  VALIDATION_ERROR: ServerMindError,
  CONFLICT: ServerMindError,
  SERVER_BUSY: ServerMindError,
  RATE_LIMITED: ServerMindError,
};

export function errorFromResponse(status: number, payload: unknown): ServerMindError {
  const error =
    payload && typeof payload === "object" && "error" in payload
      ? ((payload as { error?: Record<string, unknown> }).error ?? {})
      : {};
  const code = String(error.code ?? `HTTP_${status}`);
  const message = String(error.message ?? `HTTP ${status}`);
  const ErrorType = ERROR_TYPES[code] ?? ServerMindError;
  return new ErrorType(message, {
    code,
    status,
    details: (error.details as Record<string, unknown>) ?? {},
    retryable: Boolean(error.retryable),
    remediation: error.remediation ? String(error.remediation) : undefined,
  });
}
