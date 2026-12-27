import { useEffect, useState } from "react";
import {
  studioFlowClient,
  type PortalAlbumViewDTO,
  type PortalDeliveryStatusDTO,
  type PortalPhotoAssetDTO,
} from "../api/client";
import { useI18n } from "../i18n";
import { useTenantBranding } from "../theme/BrandingProvider";

interface Props {
  albumId: string;
}

// Capture and clear URL hash grant token once outside StrictMode double-effects so the raw
// credential is removed from browser history/Referer immediately while surviving StrictMode.
let capturedGrantToken: string | null = null;
function consumeGrantTokenFromLocation(): string | null {
  if (capturedGrantToken !== null) {
    return capturedGrantToken;
  }
  const hash = window.location.hash;
  if (hash.startsWith("#grant=")) {
    const raw = decodeURIComponent(hash.slice("#grant=".length)).trim();
    if (raw) {
      capturedGrantToken = raw;
      window.history.replaceState(null, "", window.location.pathname);
      return raw;
    }
  }
  return null;
}

export function CustomerPortalPage({ albumId }: Props) {
  const apiBase = studioFlowClient.getApiBaseUrl();
  const { branding, setBranding, resetBranding } = useTenantBranding();
  const { locale, toggleLocale, t, statusLabel } = useI18n();

  const [album, setAlbum] = useState<PortalAlbumViewDTO | null>(null);
  const [deliveryStatus, setDeliveryStatus] = useState<PortalDeliveryStatusDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedAsset, setSelectedAsset] = useState<PortalPhotoAssetDTO | null>(null);
  const [downloadStatus, setDownloadStatus] = useState<string | null>(null);
  const [zipError, setZipError] = useState<string | null>(null);
  const [zipBusy, setZipBusy] = useState(false);
  const [favoritesOnly, setFavoritesOnly] = useState(false);

  useEffect(() => {
    let active = true;

    async function bootstrapPortal() {
      setLoading(true);
      setError(null);
      resetBranding();

      try {
        const grantToken = consumeGrantTokenFromLocation();
        if (grantToken) {
          const exchangeRes = await fetch(`${apiBase}/api/v1/portal/photo-sessions/exchange`, {
            method: "POST",
            credentials: "include",
            referrerPolicy: "no-referrer",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ accessToken: grantToken }),
          });
          if (!exchangeRes.ok) {
            const errBody = (await exchangeRes.json().catch(() => null)) as
              | { error?: { message?: string } }
              | null;
            throw new Error(
              errBody?.error?.message ??
                "This photo delivery link is invalid, expired, or has been revoked.",
            );
          }
        }

        const viewRes = await fetch(`${apiBase}/api/v1/portal/albums/${albumId}`, {
          method: "GET",
          credentials: "include",
          referrerPolicy: "no-referrer",
        });
        if (!viewRes.ok) {
          const errBody = (await viewRes.json().catch(() => null)) as
            | { error?: { message?: string } }
            | null;
          throw new Error(
            errBody?.error?.message ??
              "You do not have permission to view this photo album.",
          );
        }

        const data = (await viewRes.json()) as PortalAlbumViewDTO;
        if (!active) return;

        setAlbum(data);
        setBranding({
          studioName: data.branding.studioName,
          logoUrl: data.branding.logoUrl,
          primaryColor: data.branding.primaryColor,
          accentColor: data.branding.accentColor,
          surfaceColor: data.branding.surfaceColor,
          primaryForegroundColor: data.branding.primaryForegroundColor,
          accentForegroundColor: data.branding.accentForegroundColor,
          surfaceForegroundColor: data.branding.surfaceForegroundColor,
        });

        // Optionally fetch production delivery status (best-effort, non-blocking)
        void fetch(`${apiBase}/api/v1/portal/albums/${albumId}/delivery-status`, {
          method: "GET",
          credentials: "include",
          referrerPolicy: "no-referrer",
        })
          .then((r) => (r.ok ? (r.json() as Promise<PortalDeliveryStatusDTO>) : null))
          .then((ds) => {
            if (active && ds) setDeliveryStatus(ds);
          })
          .catch(() => {
            // Non-blocking
          });
      } catch (err) {
        if (!active) return;
        setAlbum(null);
        setError(
          err instanceof Error
            ? err.message
            : "This photo delivery link is expired or revoked.",
        );
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }

    void bootstrapPortal();
    return () => {
      active = false;
    };
  }, [albumId, apiBase, resetBranding, setBranding]);

  async function handleDownloadAsset(asset: PortalPhotoAssetDTO) {
    if (!asset.downloadUrl) return;
    setDownloadStatus(null);
    try {
      const res = await fetch(`${apiBase}${asset.downloadUrl}`, {
        method: "GET",
        credentials: "include",
        referrerPolicy: "no-referrer",
      });
      if (!res.ok) {
        const errBody = (await res.json().catch(() => null)) as
          | { error?: { message?: string } }
          | null;
        throw new Error(errBody?.error?.message ?? `Download denied (${res.status}).`);
      }
      const blob = await res.blob();
      const blobUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = blobUrl;
      anchor.download = asset.displayFilename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(blobUrl);
      setDownloadStatus(`Downloaded ${asset.displayFilename} (${blob.size} bytes).`);
    } catch (err) {
      setDownloadStatus(err instanceof Error ? err.message : "Download failed.");
    }
  }

  async function handleToggleFavorite(asset: PortalPhotoAssetDTO) {
    if (!album) return;
    setZipError(null);
    const method = asset.isFavorite ? "DELETE" : "PUT";
    try {
      const res = await fetch(
        `${apiBase}/api/v1/portal/albums/${album.albumId}/assets/${asset.id}/favorite`,
        {
          method,
          credentials: "include",
          referrerPolicy: "no-referrer",
        },
      );
      if (!res.ok) {
        const errBody = (await res.json().catch(() => null)) as
          | { error?: { message?: string } }
          | null;
        throw new Error(errBody?.error?.message ?? "Failed to update favorite.");
      }
      const favData = (await res.json()) as {
        favoriteCount: number;
        assetIds: string[];
      };
      const favSet = new Set(favData.assetIds);
      setAlbum((prev) =>
        prev
          ? {
              ...prev,
              favoriteCount: favData.favoriteCount,
              assets: prev.assets.map((item) => ({
                ...item,
                isFavorite: favSet.has(item.id),
              })),
            }
          : prev,
      );
    } catch (err) {
      setZipError(err instanceof Error ? err.message : "Failed to update favorite.");
    }
  }

  async function handleDownloadZip(mode: "favorites" | "all") {
    if (!album) return;
    setZipBusy(true);
    setZipError(null);
    setDownloadStatus(null);
    try {
      const res = await fetch(`${apiBase}/api/v1/portal/albums/${album.albumId}/download-zip`, {
        method: "POST",
        credentials: "include",
        referrerPolicy: "no-referrer",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
      if (!res.ok) {
        const errBody = (await res.json().catch(() => null)) as
          | { error?: { message?: string } }
          | null;
        throw new Error(
          errBody?.error?.message ?? `ZIP export failed (${res.status}).`,
        );
      }
      const blob = await res.blob();
      const blobUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = blobUrl;
      anchor.download = `${album.title.replace(/[^A-Za-z0-9._-]+/g, "_") || "album"}.zip`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(blobUrl);
      setDownloadStatus(`Downloaded ${mode} ZIP archive (${blob.size} bytes).`);
    } catch (err) {
      setZipError(err instanceof Error ? err.message : "ZIP export failed.");
    } finally {
      setZipBusy(false);
    }
  }

  const displayedAssets = album
    ? favoritesOnly
      ? album.assets.filter((a) => a.isFavorite)
      : album.assets
    : [];

  return (
    <div className="sf-shell" data-testid="customer-portal-shell">
      <header className="sf-topbar">
        <div className="sf-topbar-brand">
          {branding.logoUrl ? (
            <img
              src={branding.logoUrl}
              alt={`${branding.studioName} logo`}
              className="sf-brand-logo"
            />
          ) : (
            <span className="sf-brand-mark">SF</span>
          )}
          <div style={{ minWidth: 0 }}>
            <h1 data-testid="portal-brand-name">{branding.studioName}</h1>
            <p className="sf-topbar-subtitle">{t("portalSubtitle")}</p>
          </div>
        </div>
        <button
          type="button"
          className="sf-icon-btn"
          data-testid="portal-lang-toggle"
          onClick={toggleLocale}
        >
          {locale.toUpperCase()}
        </button>
      </header>

      <main className="sf-main">
        {loading ? (
          <div className="sf-card" data-testid="portal-loading">
            {t("portalLoading")}
          </div>
        ) : error ? (
          <section className="sf-card" data-testid="portal-error-state">
            <h2>{t("portalUnavailableTitle")}</h2>
            <p className="sf-alert" role="alert">
              {error}
            </p>
            <p className="sf-muted">{t("portalContactStudio")}</p>
          </section>
        ) : album ? (
          <div className="sf-stack" data-testid="portal-album-view">
            <section className="sf-card">
              <h2 data-testid="portal-album-title">{album.title}</h2>
              {deliveryStatus?.hasProductionJob && (
                <p
                  data-testid="portal-delivery-state"
                  data-status={
                    deliveryStatus.isDelivered
                      ? "DELIVERED"
                      : (deliveryStatus.productionStatus ?? "IN_PROGRESS").toUpperCase()
                  }
                >
                  {t("portalDeliveryStatus")}:{" "}
                  <span className="sf-badge">
                    {statusLabel(
                      deliveryStatus.isDelivered
                        ? "delivered"
                        : (deliveryStatus.productionStatus ?? "in_progress"),
                    )}
                  </span>{" "}
                  ({deliveryStatus.visiblePhotosCount} / {deliveryStatus.deliveredPhotosTarget}{" "}
                  {t("portalDeliverableReady")})
                </p>
              )}
              {album.description && <p className="sf-muted">{album.description}</p>}
              <p className="sf-muted">
                {album.assets.length} {t("portalPhotosCount")} ·{" "}
                <strong
                  data-testid="portal-favorite-count"
                  data-count={album.favoriteCount}
                >
                  {album.favoriteCount} {t("portalFavoritesCount")}
                </strong>{" "}
                ·{" "}
                {album.allowDownload ? t("portalDownloadsEnabled") : t("portalPreviewOnly")}
              </p>
              <div className="sf-row" style={{ marginTop: "0.75rem" }}>
                <label className="sf-row" style={{ gap: "0.35rem" }}>
                  <input
                    type="checkbox"
                    data-testid="portal-filter-favorites"
                    checked={favoritesOnly}
                    onChange={(e) => setFavoritesOnly(e.target.checked)}
                  />
                  {t("portalShowFavoritesOnly")}
                </label>
                {album.allowDownload && (
                  <>
                    <button
                      type="button"
                      data-testid="portal-download-favorites-zip"
                      disabled={zipBusy || album.favoriteCount === 0}
                      onClick={() => void handleDownloadZip("favorites")}
                    >
                      {zipBusy
                        ? "ZIP..."
                        : `${t("portalDownloadFavoritesZip")} (${album.favoriteCount})`}
                    </button>
                    <button
                      type="button"
                      data-testid="portal-download-all-zip"
                      disabled={zipBusy || album.assets.length === 0}
                      onClick={() => void handleDownloadZip("all")}
                    >
                      {zipBusy ? "ZIP..." : t("portalDownloadAllZip")}
                    </button>
                  </>
                )}
              </div>
              {zipError && (
                <div className="sf-alert" role="alert" data-testid="portal-zip-error">
                  {zipError}
                </div>
              )}
              {downloadStatus && (
                <div className="sf-notice" data-testid="portal-download-status">
                  {downloadStatus}
                </div>
              )}
            </section>

            <section className="sf-portal-gallery" data-testid="portal-gallery-grid">
              {displayedAssets.map((asset) => (
                <article
                  key={asset.id}
                  className="sf-photo-tile"
                  data-testid={`portal-photo-${asset.displayFilename}`}
                >
                  <img
                    className="sf-photo-thumb"
                    src={`${apiBase}${asset.thumbnailUrl}`}
                    alt={asset.displayFilename}
                    crossOrigin="use-credentials"
                    referrerPolicy="no-referrer"
                    onClick={() => setSelectedAsset(asset)}
                  />
                  <div className="sf-photo-meta">
                    <strong>{asset.displayFilename}</strong>
                    <span className="sf-muted">
                      {asset.width}×{asset.height}
                    </span>
                    <div className="sf-row">
                      <button
                        type="button"
                        data-testid={`portal-fav-btn-${asset.displayFilename}`}
                        data-favorited={asset.isFavorite ? "true" : "false"}
                        onClick={() => void handleToggleFavorite(asset)}
                      >
                        {asset.isFavorite ? `♥ ${t("portalFavorited")}` : `♡ ${t("portalFavorite")}`}
                      </button>
                      <button
                        type="button"
                        data-testid={`portal-preview-btn-${asset.displayFilename}`}
                        onClick={() => setSelectedAsset(asset)}
                      >
                        {t("portalPreview")}
                      </button>
                      {asset.canDownload && asset.downloadUrl && (
                        <button
                          type="button"
                          data-testid={`portal-download-btn-${asset.displayFilename}`}
                          onClick={() => void handleDownloadAsset(asset)}
                        >
                          {t("portalDownload")}
                        </button>
                      )}
                    </div>
                  </div>
                </article>
              ))}
            </section>
          </div>
        ) : null}
      </main>

      {selectedAsset && (
        <div
          className="sf-lightbox-backdrop"
          role="dialog"
          aria-modal="true"
          data-testid="portal-lightbox"
        >
          <div className="sf-lightbox-dialog">
            <div className="sf-card-header">
              <strong>{selectedAsset.displayFilename}</strong>
              <div className="sf-row">
                {selectedAsset.canDownload && selectedAsset.downloadUrl && (
                  <button
                    type="button"
                    onClick={() => void handleDownloadAsset(selectedAsset)}
                  >
                    Download Full Resolution
                  </button>
                )}
                <button
                  type="button"
                  data-testid="portal-lightbox-close"
                  onClick={() => setSelectedAsset(null)}
                >
                  Close
                </button>
              </div>
            </div>
            <img
              className="sf-lightbox-img"
              src={`${apiBase}${selectedAsset.previewUrl}`}
              alt={selectedAsset.displayFilename}
              crossOrigin="use-credentials"
              referrerPolicy="no-referrer"
            />
          </div>
        </div>
      )}
    </div>
  );
}
