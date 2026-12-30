/** apiClient.js Single fetch wrapper. */

export class ApiError extends Error {
  constructor(code, message, details = {}, status = 0) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.details = details;
    this.status = status;
  }
}

export async function apiFetch(url, options = {}) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (err) {
    throw new ApiError("network_error", "Cannot reach the backend server.", {
      reason: err.message,
    });
  }

  let body = null;
  try {
    body = await response.json();
  } catch {
    /* no body */
  }

  if (!response.ok) {
    throw toApiError(body, response.status);
  }
  return body;
}

/** POST a FormData body with upload progress. fetch() cannot report how much of a request body has been sent. */
export function apiUpload(url, body, { onUploadProgress, signal } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.responseType = "text";
    if (onUploadProgress) {
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable && e.total) onUploadProgress(e.loaded / e.total);
      };
      xhr.upload.onload = () => onUploadProgress(1);
    }
    xhr.onload = () => {
      let parsed = null;
      try {
        parsed = JSON.parse(xhr.responseText);
      } catch {
        /* no body */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(parsed);
      else reject(toApiError(parsed, xhr.status));
    };
    xhr.onerror = () =>
      reject(
        new ApiError("network_error", "Cannot reach the backend server.", {}),
      );
    xhr.onabort = () =>
      reject(new ApiError("aborted", "The scan was cancelled.", {}));
    if (signal) {
      if (signal.aborted) {
        xhr.abort();
        return;
      }
      signal.addEventListener("abort", () => xhr.abort(), { once: true });
    }
    xhr.send(body);
  });
}

/** Turn whatever the backend sent into a readable error. */
function toApiError(body, status) {
  if (body?.error) {
    const e = body.error;
    return new ApiError(e.code, e.message, e.details, status);
  }

  const detail = body?.detail;
  if (typeof detail === "string") {
    return new ApiError("request_failed", detail, {}, status);
  }

  if (Array.isArray(detail) && detail.length) {
    // `loc` is ["body", "field", ...]; the first entry is the source, so the
    // field name a shopper would recognise starts at index 1.
    const fields = {};
    const parts = detail.map((d) => {
      const field = Array.isArray(d.loc) ? d.loc.slice(1).join(".") : "";
      const msg = String(d.msg || "Invalid value").replace(
        /^Value error,\s*/,
        "",
      );
      if (field) fields[field] = msg;
      return field ? `${prettyField(field)}: ${msg}` : msg;
    });
    return new ApiError(
      "validation_error",
      parts.join(" · "),
      { fields },
      status,
    );
  }

  return new ApiError(
    "unknown",
    `Request failed (HTTP ${status}).`,
    {},
    status,
  );
}

/** "shipping_address" reads as "Shipping address" to anyone but a developer. */
function prettyField(name) {
  const label = name.replace(/_/g, " ").replace(/\bcustomer /i, "");
  return label.charAt(0).toUpperCase() + label.slice(1);
}
