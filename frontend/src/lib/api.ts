/** The only way the pages talk to the backend. Every access decision is made there. */

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

type Method = "GET" | "POST" | "PUT" | "DELETE";

export async function api<T>(path: string, method: Method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Can't reach the server. Check your connection.");
  }
  if (!response.ok) throw new ApiError(response.status, await reasonOf(response));
  return response.status === 204 ? (undefined as T) : response.json();
}

async function reasonOf(response: Response): Promise<string> {
  const detail = await response.json().then(
    (answer) => answer.detail,
    () => null,
  );
  if (typeof detail === "string") return `${detail}.`;
  if (Array.isArray(detail) && detail.length) {
    const field = detail[0].loc?.at(-1);
    return `Check the field "${field}": ${detail[0].msg}.`;
  }
  return `The server answered with an error (${response.status}).`;
}
