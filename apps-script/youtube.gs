const MUSIC_CATEGORY_ID = "10";  // YouTube's "Music" category
const MIN_SONG_SECONDS = 60;     // Shorts are almost always under this
const MAX_RESULTS = 8;

function searchMusic(query) {
  if (!query || !query.trim()) {
    throw new Error("Music search query is empty.");
  }

  const cleanQuery = query.trim();
  const cache = CacheService.getScriptCache();
  const cacheKey = "yt_music_v3_" + cleanQuery
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .slice(0, 110);

  const cached = cache.get(cacheKey);
  if (cached) {
    const parsed = JSON.parse(cached);
    if (Array.isArray(parsed) && parsed.length > 0) return parsed;
  }

  // 1. Search only the Music category, embeddable videos only.
  const search = YouTube.Search.list("id,snippet", {
    q: cleanQuery,
    type: "video",
    videoCategoryId: MUSIC_CATEGORY_ID,
    videoEmbeddable: "true",
    videoSyndicated: "true",
    order: "relevance",
    maxResults: 25
  });

  const candidates = (search.items || []).filter(item => item.id && item.id.videoId);
  if (candidates.length === 0) return [];

  // 2. One cheap videos.list call (1 quota unit) for durations and embed status.
  const details = YouTube.Videos.list("contentDetails,status", {
    id: candidates.map(item => item.id.videoId).join(",")
  });

  const detailById = {};
  (details.items || []).forEach(video => { detailById[video.id] = video; });

  const tracks = [];

  for (const item of candidates) {
    const videoId = item.id.videoId;
    const detail = detailById[videoId];
    if (!detail) continue;

    if (detail.status && detail.status.embeddable === false) continue;

    const seconds = parseIsoDurationSeconds(
      detail.contentDetails && detail.contentDetails.duration
    );
    if (seconds < MIN_SONG_SECONDS) continue;   // drops Shorts

    const title = item.snippet.title || "";
    if (/#shorts/i.test(title)) continue;        // Shorts often carry this tag

    const thumbs = item.snippet.thumbnails || {};
    tracks.push({
      videoId: videoId,
      title: title,
      channel: item.snippet.channelTitle || "",
      thumbnail: (thumbs.medium && thumbs.medium.url) ||
                 (thumbs.default && thumbs.default.url) || "",
      durationSeconds: seconds
    });

    if (tracks.length === MAX_RESULTS) break;
  }

  if (tracks.length > 0) {
    cache.put(cacheKey, JSON.stringify(tracks), 3600);
  }
  return tracks;
}

function parseIsoDurationSeconds(iso) {
  const m = /^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$/.exec(iso || "");
  if (!m) return 0;
  return (parseInt(m[1] || "0", 10) * 3600) +
         (parseInt(m[2] || "0", 10) * 60) +
         parseInt(m[3] || "0", 10);
}
