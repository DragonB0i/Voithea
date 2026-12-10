
const CONFIG = {
  MAX_MESSAGES: 50,
  MAX_STORED_IDS: 300,
  MAX_PENDING_IDS: 100,
  MAX_FETCH: 10,
  BASELINE_KEY: "VOITHEA_BASELINE_IDS",
  PENDING_KEY: "VOITHEA_PENDING_IDS",
  TOKEN_KEY: "VOITHEA_API_TOKEN",
  TRIGGER_FUNCTION: "checkForNewEmails"
};

function doGet() {
  return jsonResponse({
    success: true,
    service: "Voithea Mail Bridge",
    version: "3.0",
    status: "online"
  });
}

function doPost(e) {
  try {
    if (!e || !e.postData || !e.postData.contents) {
      return jsonResponse({ success: false, error: "Missing request body." });
    }

    const request = JSON.parse(e.postData.contents);
    const suppliedToken = String(request.token || "");
    const savedToken = PropertiesService.getScriptProperties()
      .getProperty(CONFIG.TOKEN_KEY);

    if (!savedToken || suppliedToken !== savedToken) {
      return jsonResponse({ success: false, error: "Unauthorized." });
    }

    
switch (String(request.action || "").toLowerCase()) {
  case "fetch":
    return jsonResponse(fetchPendingEmails());

  case "ack":
    return jsonResponse(acknowledgeEmails(request.ids));

  case "start_monitoring":
    return jsonResponse(startMonitoring());

  case "stop_monitoring":
    return jsonResponse(stopMonitoring());

  // YOUTUBE MUSIC
  case "search_music": {
    const query = String(request.query || "").trim();

    if (!query) {
      return jsonResponse({
        success: false,
        error: "Music search query is required."
      });
    }

    return jsonResponse({
      success: true,
      query: query,
      tracks: searchMusic(query)
    });
  }

  default:
    return jsonResponse({
      success: false,
      error: "Unknown action."
    });
}
 } catch (error) {
    return jsonResponse({
      success: false,
      error: String(error && error.message ? error.message : error)
    });
  }
} 
function jsonResponse(data) {
  return ContentService
    .createTextOutput(JSON.stringify(data))
    .setMimeType(ContentService.MimeType.JSON);
}

function getAccountEmail() {
  const profile = Gmail.Users.getProfile("me");
  return profile.emailAddress || "";
}

function getMessageDetails(messageId) {
  const message = Gmail.Users.Messages.get("me", messageId, {
    format: "metadata",
    metadataHeaders: ["From", "To", "Subject", "Date"]
  });

  const headers = {};
  const headerList =
    message.payload && message.payload.headers
      ? message.payload.headers
      : [];

  headerList.forEach(function(header) {
    headers[String(header.name).toLowerCase()] = header.value || "";
  });

  return {
    id: message.id || messageId,
    threadId: message.threadId || "",
    sender: headers.from || "Unknown sender",
    recipient: headers.to || "",
    subject: headers.subject || "(No subject)",
    date: headers.date || "",
    snippet: message.snippet || ""
  };
}

function initializeBaseline() {
  const properties = PropertiesService.getScriptProperties();

  const response = Gmail.Users.Messages.list("me", {
    labelIds: ["INBOX"],
    maxResults: CONFIG.MAX_MESSAGES
  });

  const messages = response.messages || [];
  const ids = messages.map(function(message) {
    return message.id;
  });

  properties.setProperty(
    CONFIG.BASELINE_KEY,
    JSON.stringify(ids.slice(0, CONFIG.MAX_STORED_IDS))
  );

  properties.setProperty(CONFIG.PENDING_KEY, JSON.stringify([]));

  return ids.length;
}

function checkForNewEmails() {
  const lock = LockService.getScriptLock();

  if (!lock.tryLock(20000)) {
    return;
  }

  try {
    const properties = PropertiesService.getScriptProperties();

    let baseline = JSON.parse(
      properties.getProperty(CONFIG.BASELINE_KEY) || "null"
    );

    let pending = JSON.parse(
      properties.getProperty(CONFIG.PENDING_KEY) || "[]"
    );

    if (!Array.isArray(baseline)) {
      initializeBaseline();
      return;
    }

    const response = Gmail.Users.Messages.list("me", {
      q: "in:inbox -from:me",
      maxResults: CONFIG.MAX_MESSAGES
    });

    const messages = response.messages || [];
    const known = new Set(baseline);
    const pendingSet = new Set(pending);

    const newlyFound = messages
      .map(function(message) { return message.id; })
      .filter(function(id) {
        return id && !known.has(id) && !pendingSet.has(id);
      });

    // Add only IDs that fit in the pending queue.
    // IDs that do not fit remain outside the baseline and can be
    // discovered during a later trigger run.
    const availableSlots = Math.max(
      0,
      CONFIG.MAX_PENDING_IDS - pending.length
    );

    const accepted = newlyFound.slice(0, availableSlots);

    pending = accepted.concat(pending);

    const acceptedSet = new Set(accepted);
    const updatedBaseline = messages
      .map(function(message) { return message.id; })
      .filter(function(id) {
        return id && (known.has(id) || acceptedSet.has(id));
      });

    properties.setProperty(
      CONFIG.PENDING_KEY,
      JSON.stringify(pending.slice(0, CONFIG.MAX_PENDING_IDS))
    );

    properties.setProperty(
      CONFIG.BASELINE_KEY,
      JSON.stringify(updatedBaseline.slice(0, CONFIG.MAX_STORED_IDS))
    );

  } finally {
    lock.releaseLock();
  }
}

function fetchPendingEmails() {
  const properties = PropertiesService.getScriptProperties();

  const pending = JSON.parse(
    properties.getProperty(CONFIG.PENDING_KEY) || "[]"
  );

  const selectedIds = pending.slice(0, CONFIG.MAX_FETCH);
  const emails = [];

  selectedIds.forEach(function(id) {
    try {
      emails.push(getMessageDetails(id));
    } catch (error) {
      // A message may have been deleted or become inaccessible.
      // Keep its ID pending so the client can report/acknowledge it.
      emails.push({
        id: id,
        threadId: "",
        sender: "Unavailable",
        recipient: "",
        subject: "Email could not be retrieved",
        date: "",
        snippet: String(error.message || error)
      });
    }
  });

  return {
    success: true,
    account: getAccountEmail(),
    count: emails.length,
    emails: emails
  };
}

function acknowledgeEmails(ids) {
  if (!Array.isArray(ids)) {
    return { success: false, error: "IDs must be an array." };
  }

  const lock = LockService.getScriptLock();

  if (!lock.tryLock(20000)) {
    return { success: false, error: "Bridge is busy. Try again." };
  }

  try {
    const properties = PropertiesService.getScriptProperties();

    const pending = JSON.parse(
      properties.getProperty(CONFIG.PENDING_KEY) || "[]"
    );

    const acknowledgedIds = new Set(
      ids.map(function(id) { return String(id); })
    );

    const remaining = pending.filter(function(id) {
      return !acknowledgedIds.has(String(id));
    });

    properties.setProperty(
      CONFIG.PENDING_KEY,
      JSON.stringify(remaining)
    );

    return {
      success: true,
      acknowledged: pending.length - remaining.length,
      remaining: remaining.length
    };

  } finally {
    lock.releaseLock();
  }
}

function startMonitoring() {
  const properties = PropertiesService.getScriptProperties();

  if (!properties.getProperty(CONFIG.BASELINE_KEY)) {
    initializeBaseline();
  }

  const existing = ScriptApp.getProjectTriggers();

  existing.forEach(function(trigger) {
    if (trigger.getHandlerFunction() === CONFIG.TRIGGER_FUNCTION) {
      ScriptApp.deleteTrigger(trigger);
    }
  });

  ScriptApp.newTrigger(CONFIG.TRIGGER_FUNCTION)
    .timeBased()
    .everyMinutes(1)
    .create();

  return {
    success: true,
    monitoring: true,
    intervalMinutes: 1
  };
}

function stopMonitoring() {
  const triggers = ScriptApp.getProjectTriggers();
  let removed = 0;

  triggers.forEach(function(trigger) {
    if (trigger.getHandlerFunction() === CONFIG.TRIGGER_FUNCTION) {
      ScriptApp.deleteTrigger(trigger);
      removed++;
    }
  });

  return {
    success: true,
    monitoring: false,
    removedTriggers: removed
  };
}

// Run this manually once in each Apps Script project if you need
// to set or replace its API token.
function setVoitheaApiToken(token) {
  if (!token || String(token).trim().length < 20) {
    throw new Error("Use a token with at least 20 characters.");
  }

  PropertiesService.getScriptProperties().setProperty(
    CONFIG.TOKEN_KEY,
    String(token).trim()
  );
}

// Optional manual initialization. Do not run this while monitoring
// if you want to preserve the current pending queue.
function resetVoitheaBaseline() {
  return initializeBaseline();
}
