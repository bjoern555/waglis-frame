// Inky Frame Worker: upload page, queue/plan management, nightly rotation, API for the Pi.
//
// Page (needs the login cookie):
//   GET    /                     the single-page app (login, upload, queue)
//   POST   /api/login            {password} → sets the login cookie
//   POST   /api/logout
//   GET    /api/state            current image, queue, plans
//   POST   /api/upload           multipart: image, thumb, mode=now|queue|date, date, yearly, replace
//   PUT    /api/queue            {ids: [...]} new queue order
//   POST   /api/show             {id} show this image now
//   DELETE /api/queue/<id>       remove from queue
//   DELETE /api/plans/<id>       remove a planned date
//   GET    /img/<id>[?thumb=1]   image or thumbnail
// Pi (Authorization: Bearer FRAME_TOKEN):
//   GET    /api/latest           {"key": "...", "uploaded_at": "..."}: what the frame should show
//   GET    /api/image/<key>      image bytes
// Cron (hourly): at/after 3:00 Swiss time, once per day: planned photo for today, else next in queue.
//
// Secrets: UPLOAD_PASSWORD, FRAME_TOKEN. Bindings: STORE (KV, image bytes), DB (D1, everything else).

import PAGE from "./page.html";
import ICON_192 from "./icons/icon-192.png";
import ICON_512 from "./icons/icon-512.png";
import APPLE_ICON from "./icons/apple-touch-icon.png";
import FAVICON from "./icons/favicon.png";
import FONT_TYPEWRITER from "./fonts/CourierPrime-Regular.ttf";

const APP_NAME = "Wagli's Frame";
const STATIC = {
  "/icon-192.png": ICON_192, "/icon-512.png": ICON_512,
  "/apple-touch-icon.png": APPLE_ICON, "/favicon.png": FAVICON, "/favicon.ico": FAVICON,
};
const MANIFEST = JSON.stringify({
  name: APP_NAME, short_name: APP_NAME, start_url: "/", scope: "/", display: "standalone",
  background_color: "#ffffff", theme_color: "#ffffff", lang: "gsw",
  icons: [
    { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
    { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
  ],
});

const QUEUE_LIMIT = 100;
const FRAME_ONLINE_MS = 3 * 60 * 1000; // the Pi polls every 60 s; 3 missed polls → offline
const ROTATION_HOUR = 3;
const TZ = "Europe/Zurich";
const MAX_BYTES = 20 * 1024 * 1024; // KV values can be up to 25 MiB
const ALLOWED_TYPES = { "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp" };
const COOKIE = "inky_auth";

export default {
  async fetch(request, env) {
    try {
      return await route(request, env);
    } catch (err) {
      console.error(err);
      return json({ error: "Öppis isch schiefgange. Probier's nomal." }, 500);
    }
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(rotateIfDue(env));
  },
};

async function route(request, env) {
  const url = new URL(request.url);
  const { pathname } = url;
  const method = request.method;

  if (method === "GET" && pathname === "/") {
    return new Response(PAGE, {
      headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-cache" },
    });
  }

  if (method === "GET" && STATIC[pathname]) {
    return new Response(STATIC[pathname], { headers: { "content-type": "image/png", "cache-control": "public, max-age=86400" } });
  }
  if (method === "GET" && pathname === "/fonts/typewriter.ttf") {
    return new Response(FONT_TYPEWRITER, { headers: { "content-type": "font/ttf", "cache-control": "public, max-age=604800" } });
  }
  if (method === "GET" && pathname === "/manifest.webmanifest") {
    return new Response(MANIFEST, { headers: { "content-type": "application/manifest+json", "cache-control": "public, max-age=3600" } });
  }

  // ----- Pi -----
  if (pathname === "/api/latest" || pathname.startsWith("/api/image/")) {
    if (!(await piAuthorized(request, env))) return json({ error: "unauthorized" }, 401);
    if (pathname === "/api/latest") {
      // Heartbeat for the online light in the app (D1, not KV: KV allows only 1k writes/day).
      await setState(env, "frame_seen", new Date().toISOString());
      const cur = await getCurrent(env);
      return json(cur ? { key: cur.key, uploaded_at: cur.since } : { key: null });
    }
    const key = decodeURIComponent(pathname.slice("/api/image/".length));
    if (!key.startsWith("images/")) return json({ error: "not found" }, 404);
    return kvImage(env, key);
  }

  // ----- Login -----
  if (method === "POST" && pathname === "/api/login") {
    const body = await request.json().catch(() => ({}));
    if (!(await secretMatches(String(body.password || ""), env.UPLOAD_PASSWORD))) {
      return json({ error: "Falsches Passwort." }, 401);
    }
    return json({ ok: true }, 200, {
      "set-cookie": `${COOKIE}=${await sessionToken(env)}; Path=/; Max-Age=31536000; HttpOnly; Secure; SameSite=Lax`,
    });
  }
  if (method === "POST" && pathname === "/api/logout") {
    return json({ ok: true }, 200, { "set-cookie": `${COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax` });
  }

  // ----- Everything else needs the login cookie -----
  if (!(await loggedIn(request, env))) return json({ error: "Bitte zerscht iilogge." }, 401);

  if (method === "GET" && pathname === "/api/state") return json(await state(env));
  if (method === "POST" && pathname === "/api/upload") return upload(request, env);

  if (method === "PUT" && pathname === "/api/queue") {
    const { ids } = await request.json().catch(() => ({}));
    const rows = (await env.DB.prepare("SELECT image_id FROM queue").all()).results;
    const existing = new Set(rows.map((r) => r.image_id));
    if (!Array.isArray(ids) || ids.length !== existing.size || !ids.every((id) => existing.has(id))) {
      return json({ error: "D Warteschlange het sich gänderet. Lad d Siite neu." }, 409);
    }
    await env.DB.batch(ids.map((id, i) => env.DB.prepare("UPDATE queue SET pos = ? WHERE image_id = ?").bind(i, id)));
    return json({ ok: true });
  }

  if (method === "POST" && pathname === "/api/show") {
    const { id } = await request.json().catch(() => ({}));
    if (!(await imageExists(env, id))) return json({ error: "Bild nöd gfunde." }, 404);
    await setCurrent(env, id, "now");
    await collectGarbage(env);
    return json({ ok: true });
  }

  if (method === "DELETE" && pathname.startsWith("/api/queue/")) {
    const id = decodeURIComponent(pathname.slice("/api/queue/".length));
    await env.DB.prepare("DELETE FROM queue WHERE image_id = ?").bind(id).run();
    await collectGarbage(env);
    return json({ ok: true });
  }

  if (method === "DELETE" && pathname.startsWith("/api/plans/")) {
    const id = Number(pathname.slice("/api/plans/".length));
    await env.DB.prepare("DELETE FROM plans WHERE id = ?").bind(id).run();
    await collectGarbage(env);
    return json({ ok: true });
  }

  if (method === "GET" && pathname.startsWith("/img/")) {
    const id = decodeURIComponent(pathname.slice("/img/".length));
    const img = await env.DB.prepare("SELECT key, thumb_key FROM images WHERE id = ?").bind(id).first();
    if (!img) return json({ error: "not found" }, 404);
    const key = url.searchParams.has("thumb") && img.thumb_key ? img.thumb_key : img.key;
    return kvImage(env, key, { "cache-control": "private, max-age=86400" });
  }

  return json({ error: "not found" }, 404);
}

// ---------------------------------------------------------------- upload

async function upload(request, env) {
  let form;
  try {
    form = await request.formData();
  } catch {
    return json({ error: "Ungültige Upload." }, 400);
  }
  const file = form.get("image");
  const thumb = form.get("thumb");
  const mode = form.get("mode");
  if (!(file instanceof File) || file.size === 0) return json({ error: "Kei Bild übercho." }, 400);
  const ext = ALLOWED_TYPES[file.type];
  if (!ext) return json({ error: "Nur JPEG-, PNG- oder WebP-Bilder gönd." }, 415);
  if (file.size > MAX_BYTES) return json({ error: "S Bild isch z gross (max. 20 MB)." }, 413);
  if (!["now", "queue", "date"].includes(mode)) return json({ error: "Ungültigi Uswahl." }, 400);

  const now = zurichNow();
  let date = null, yearly = false, replacePlans = [];
  if (mode === "queue") {
    const { n } = await env.DB.prepare("SELECT COUNT(*) AS n FROM queue").first();
    if (n >= QUEUE_LIMIT) {
      return json({ error: `D Warteschlange isch voll (${QUEUE_LIMIT} Bilder). Lösch zerscht es Bild.` }, 409);
    }
  }
  if (mode === "date") {
    date = String(form.get("date") || "");
    yearly = form.get("yearly") === "1";
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || isNaN(Date.parse(date))) return json({ error: "Ungültigs Datum." }, 400);
    if (!yearly && date < now.date) return json({ error: "S Datum isch scho verbii." }, 400);
    replacePlans = await conflictingPlans(env, date, yearly);
    if (replacePlans.length && form.get("replace") !== "1") {
      return json({ conflict: true, error: "Für das Datum isch scho es Bild planet." }, 409);
    }
  }

  // Capture day from the photo's EXIF (read in the browser); ignore anything odd.
  let taken = String(form.get("taken") || "");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(taken) || isNaN(Date.parse(taken)) || taken > now.date || taken < "1900") taken = null;

  const id = `${new Date().toISOString().replace(/[:.]/g, "-")}-${crypto.randomUUID().slice(0, 8)}`;
  const key = `images/${id}.${ext}`;
  await env.STORE.put(key, await file.arrayBuffer(), { metadata: { contentType: file.type } });
  let thumbKey = null;
  if (thumb instanceof File && thumb.size > 0 && thumb.size < 1024 * 1024 && ALLOWED_TYPES[thumb.type]) {
    thumbKey = `thumbs/${id}.jpg`;
    await env.STORE.put(thumbKey, await thumb.arrayBuffer(), { metadata: { contentType: thumb.type } });
  }
  const stmts = [
    env.DB.prepare("INSERT INTO images (id, key, thumb_key, created_at, taken) VALUES (?, ?, ?, ?, ?)")
      .bind(id, key, thumbKey, new Date().toISOString(), taken),
  ];
  if (mode === "queue") {
    // New photos go to the front: shown next night.
    stmts.push(env.DB.prepare("INSERT INTO queue (image_id, pos) VALUES (?, COALESCE((SELECT MIN(pos) FROM queue), 0) - 1)").bind(id));
  }
  for (const p of replacePlans) stmts.push(env.DB.prepare("DELETE FROM plans WHERE id = ?").bind(p.id));

  // A photo planned for today: today's 3:00 change is already over, so show it right away.
  const isToday = mode === "date" && (yearly ? date.slice(5) === now.date.slice(5) : date === now.date);
  const showToday = isToday && now.hour >= ROTATION_HOUR;
  if (mode === "date" && !(showToday && !yearly)) {
    stmts.push(env.DB.prepare("INSERT INTO plans (image_id, date, yearly) VALUES (?, ?, ?)").bind(id, date, yearly ? 1 : 0));
  }
  await env.DB.batch(stmts);

  if (mode === "now" || showToday) await setCurrent(env, id, mode === "now" ? "now" : "date");
  await collectGarbage(env);
  return json({ ok: true, id, shownNow: mode === "now" || showToday });
}

// Plans that collide with a new plan on `date`: same day, or same MM-DD if either repeats yearly.
async function conflictingPlans(env, date, yearly) {
  const rows = (await env.DB.prepare("SELECT id, date, yearly FROM plans WHERE substr(date, 6) = ?")
    .bind(date.slice(5)).all()).results;
  return rows.filter((p) => yearly || p.yearly || p.date === date);
}

// ---------------------------------------------------------------- rotation

async function rotateIfDue(env) {
  const { date, hour } = zurichNow();
  if (hour < ROTATION_HOUR) return;
  if ((await getState(env, "last_rotation")) === date) return;
  await rotate(env, date);
  await setState(env, "last_rotation", date);
}

async function rotate(env, date) {
  const plan = await env.DB.prepare(
    "SELECT id, image_id, yearly FROM plans WHERE (yearly = 0 AND date = ?) OR (yearly = 1 AND substr(date, 6) = ?) ORDER BY id DESC LIMIT 1",
  ).bind(date, date.slice(5)).first();
  if (plan) {
    await setCurrent(env, plan.image_id, "date");
    if (!plan.yearly) await env.DB.prepare("DELETE FROM plans WHERE id = ?").bind(plan.id).run();
  } else {
    const next = await env.DB.prepare("SELECT image_id FROM queue ORDER BY pos LIMIT 1").first();
    if (next) {
      await setCurrent(env, next.image_id, "queue");
      await env.DB.prepare("UPDATE queue SET pos = (SELECT MAX(pos) FROM queue) + 1 WHERE image_id = ?")
        .bind(next.image_id).run();
    } // empty queue: keep the current photo
  }
  await collectGarbage(env);
}

// ---------------------------------------------------------------- state helpers

async function getState(env, k) {
  const row = await env.DB.prepare("SELECT v FROM state WHERE k = ?").bind(k).first();
  return row ? row.v : null;
}

async function setState(env, k, v) {
  await env.DB.prepare("INSERT INTO state (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v").bind(k, v).run();
}

async function getCurrent(env) {
  const v = await getState(env, "current");
  return v ? JSON.parse(v) : null;
}

async function setCurrent(env, id, source) {
  const img = await env.DB.prepare("SELECT key FROM images WHERE id = ?").bind(id).first();
  if (!img) return;
  await setState(env, "current", JSON.stringify({ id, key: img.key, source, since: new Date().toISOString() }));
}

async function imageExists(env, id) {
  return !!id && !!(await env.DB.prepare("SELECT 1 FROM images WHERE id = ?").bind(id).first());
}

// Delete images that are not in the queue, not planned and not on the frame right now.
async function collectGarbage(env) {
  const cur = await getCurrent(env);
  const orphans = (await env.DB.prepare(
    `SELECT id, key, thumb_key FROM images
     WHERE id NOT IN (SELECT image_id FROM queue) AND id NOT IN (SELECT image_id FROM plans) AND id != ?`,
  ).bind(cur ? cur.id : "").all()).results;
  for (const o of orphans) {
    await env.STORE.delete(o.key);
    if (o.thumb_key) await env.STORE.delete(o.thumb_key);
    await env.DB.prepare("DELETE FROM images WHERE id = ?").bind(o.id).run();
  }
}

async function state(env) {
  const cur = await getCurrent(env);
  const queue = (await env.DB.prepare("SELECT image_id AS id FROM queue ORDER BY pos").all()).results;
  const plans = (await env.DB.prepare("SELECT id, image_id, date, yearly FROM plans").all()).results;
  const { date: today } = zurichNow();
  const next = (p) => {
    if (!p.yearly) return p.date;
    const thisYear = today.slice(0, 4) + p.date.slice(4);
    return thisYear >= today ? thisYear : String(+today.slice(0, 4) + 1) + p.date.slice(4);
  };
  plans.forEach((p) => { p.next = next(p); p.yearly = !!p.yearly; });
  const curTaken = cur ? (await env.DB.prepare("SELECT taken FROM images WHERE id = ?").bind(cur.id).first())?.taken ?? null : null;
  plans.sort((a, b) => a.next.localeCompare(b.next));

  // Preview of the next 2 nightly changes (same logic as rotate()).
  const { hour } = zurichNow();
  const lastRotation = await getState(env, "last_rotation");
  const frameSeen = await getState(env, "frame_seen");
  let d = hour < ROTATION_HOUR || lastRotation !== today ? today : addDays(today, 1);
  const q = queue.map((x) => x.id);
  const upcoming = [];
  for (let k = 0; k < 2; k++, d = addDays(d, 1)) {
    const plan = plans.filter((p) => (p.yearly ? p.date.slice(5) === d.slice(5) : p.date === d))
      .sort((a, b) => b.id - a.id)[0];
    if (plan) { upcoming.push({ date: d, id: plan.image_id, kind: "date" }); continue; }
    if (q.length) { const id = q.shift(); q.push(id); upcoming.push({ date: d, id, kind: "queue" }); }
  }
  return {
    current: cur && { id: cur.id, source: cur.source, since: cur.since, taken: curTaken },
    queue: queue.map((q) => q.id),
    plans,
    upcoming,
    frame: { seen: frameSeen, online: !!frameSeen && Date.now() - Date.parse(frameSeen) < FRAME_ONLINE_MS },
    limit: QUEUE_LIMIT,
    today,
  };
}

// ---------------------------------------------------------------- utils

function addDays(iso, n) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}

function zurichNow() {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hourCycle: "h23",
    }).formatToParts(new Date()).map((p) => [p.type, p.value]),
  );
  return { date: `${parts.year}-${parts.month}-${parts.day}`, hour: Number(parts.hour) };
}

async function kvImage(env, key, extraHeaders = {}) {
  const { value, metadata } = await env.STORE.getWithMetadata(key, { type: "stream" });
  if (!value) return json({ error: "not found" }, 404);
  return new Response(value, {
    headers: { "content-type": metadata?.contentType || "application/octet-stream", ...extraHeaders },
  });
}

async function piAuthorized(request, env) {
  const auth = request.headers.get("authorization") || "";
  return secretMatches(auth.startsWith("Bearer ") ? auth.slice(7) : "", env.FRAME_TOKEN);
}

// Login cookie value: HMAC of a fixed label, keyed with the password. Changing the
// password logs everybody out.
async function sessionToken(env) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(env.UPLOAD_PASSWORD),
    { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode("inky-frame-session-v1"));
  return [...new Uint8Array(sig)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

async function loggedIn(request, env) {
  if (!env.UPLOAD_PASSWORD) return false;
  const cookie = request.headers.get("cookie") || "";
  const m = cookie.match(new RegExp(`(?:^|;\\s*)${COOKIE}=([0-9a-f]+)`));
  return !!m && secretMatches(m[1], await sessionToken(env));
}

// Constant-time comparison: hash both sides so lengths match, then compare.
async function secretMatches(given, expected) {
  if (!expected) return false; // secret not configured → deny everything
  const enc = new TextEncoder();
  const [a, b] = await Promise.all([
    crypto.subtle.digest("SHA-256", enc.encode(given)),
    crypto.subtle.digest("SHA-256", enc.encode(expected)),
  ]);
  return crypto.subtle.timingSafeEqual(a, b);
}

function json(data, status = 200, headers = {}) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}
