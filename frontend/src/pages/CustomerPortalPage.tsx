import { useEffect, useRef, useState } from "react";
import {
  studioFlowClient,
  type PortalAlbumViewDTO,
  type PortalDeliveryStatusDTO,
  type PortalPhotoAssetDTO,
} from "../api/client";
import { SfIcon } from "../components/ui/Icons";
import {
  AlertBanner,
  Button,
  EmptyState,
  StatusBadge,
  statusTone,
} from "../components/ui/Primitives";
import { useI18n } from "../i18n";
import { useTenantBranding } from "../theme/BrandingProvider";

interface Props {
  albumId: string;
  onBackToJourney?: () => void;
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

export function CustomerPortalPage({ albumId, onBackToJourney }: Props) {
  const apiBase = studioFlowClient.getApiBaseUrl();
  const { branding, setBranding, resetBranding } = useTenantBranding();
  const { locale, toggleLocale, t, statusLabel } = useI18n();

  const [album, setAlbum] = useState<PortalAlbumViewDTO | null>(null);
  const [deliveryStatus, setDeliveryStatus] = useState<PortalDeliveryStatusDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedAsset, setSelectedAsset] = useState<PortalPhotoAssetDTO | null>(null);
  const [downloadStatus, setDownloadStatus] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [favoritingId, setFavoritingId] = useState<string | null>(null);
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
                "Đường dẫn nhận ảnh không hợp lệ, đã hết hạn hoặc đã được thu hồi.",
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
              "Phiên xem ảnh đã hết hạn hoặc bạn không có quyền truy cập album này.",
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
            : "Đường dẫn nhận ảnh này đã hết hạn hoặc đã được thu hồi.",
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

  const displayedAssets = album
    ? favoritesOnly
      ? album.assets.filter((a) => a.isFavorite)
      : album.assets
    : [];

  const selectedIndex = selectedAsset
    ? displayedAssets.findIndex((a) => a.id === selectedAsset.id)
    : -1;

  const lightboxReturnRef = useRef<HTMLElement | null>(null);

  // Lightbox keyboard navigation (Escape, ArrowLeft, ArrowRight), scroll lock & return focus
  useEffect(() => {
    if (!selectedAsset) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    if (!lightboxReturnRef.current) {
      lightboxReturnRef.current = document.activeElement as HTMLElement | null;
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setSelectedAsset(null);
      } else if (e.key === "ArrowRight" && selectedIndex >= 0 && selectedIndex < displayedAssets.length - 1) {
        setSelectedAsset(displayedAssets[selectedIndex + 1]);
      } else if (e.key === "ArrowLeft" && selectedIndex > 0) {
        setSelectedAsset(displayedAssets[selectedIndex - 1]);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = prevOverflow;
    };
  }, [displayedAssets, selectedAsset, selectedIndex]);

  useEffect(() => {
    if (selectedAsset === null && lightboxReturnRef.current) {
      const target = lightboxReturnRef.current;
      lightboxReturnRef.current = null;
      if (target.isConnected && typeof target.focus === "function") {
        target.focus();
      }
    }
  }, [selectedAsset]);

  async function handleDownloadAsset(asset: PortalPhotoAssetDTO) {
    if (!asset.downloadUrl) return;
    setDownloadingId(asset.id);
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
      setDownloadStatus(err instanceof Error ? err.message : "Không thể tải ảnh xuống.");
    } finally {
      setDownloadingId(null);
    }
  }

  async function handleToggleFavorite(asset: PortalPhotoAssetDTO) {
    if (!album) return;
    setFavoritingId(asset.id);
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
        throw new Error(errBody?.error?.message ?? "Không thể cập nhật ảnh yêu thích.");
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
      setSelectedAsset((prev) =>
        prev && prev.id === asset.id ? { ...prev, isFavorite: favSet.has(prev.id) } : prev,
      );
    } catch (err) {
      setZipError(err instanceof Error ? err.message : "Không thể cập nhật ảnh yêu thích.");
    } finally {
      setFavoritingId(null);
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
        throw new Error(errBody?.error?.message ?? `ZIP export failed (${res.status}).`);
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
      setZipError(err instanceof Error ? err.message : "Không thể tạo tệp nén ZIP.");
    } finally {
      setZipBusy(false);
    }
  }

  return (
    <div className="sf-shell sf-portal-shell" data-testid="customer-portal-shell">
      <a href="#portal-content" className="sf-skip-link">
        {t("skipToMain")}
      </a>

      <header className="sf-topbar">
        <div className="sf-topbar-brand">
          {onBackToJourney && (
            <button
              type="button"
              className="sf-btn sf-btn-ghost sf-btn-sm"
              data-testid="portal-back-to-journey"
              onClick={onBackToJourney}
              style={{ marginRight: "0.25rem" }}
            >
              <SfIcon name="chevronLeft" size={16} />
              <span>Hành trình</span>
            </button>
          )}
          {branding.logoUrl ? (
            <img
              src={branding.logoUrl}
              alt={`${branding.studioName} logo`}
              width={34}
              height={34}
              className="sf-brand-logo"
            />
          ) : (
            <span className="sf-brand-mark" aria-hidden="true" translate="no">
              SF
            </span>
          )}
          <div className="sf-topbar-brand-text">
            <h1 data-testid="portal-brand-name" translate="no">
              {branding.studioName}
            </h1>
            <p className="sf-topbar-subtitle">{t("portalSubtitle")}</p>
          </div>
        </div>
        <button
          type="button"
          className="sf-icon-btn sf-topbar-lang"
          data-testid="portal-lang-toggle"
          onClick={toggleLocale}
          aria-label={locale === "vi" ? "Switch to English" : "Chuyển sang tiếng Việt"}
        >
          {locale.toUpperCase()}
        </button>
      </header>

      <main id="portal-content" tabIndex={-1} className="sf-portal-main">
        {loading ? (
          <div className="sf-portal-loading" data-testid="portal-loading" role="status" aria-busy="true">
            <p className="sf-muted">{t("portalLoading")}</p>
            <div className="sf-portal-gallery">
              {[0, 1, 2].map((i) => (
                <div key={i} className="sf-portal-skeleton-tile" />
              ))}
            </div>
          </div>
        ) : error ? (
          <section className="sf-card sf-portal-error-card" data-testid="portal-error-state">
            <div className="sf-portal-error-icon" aria-hidden="true">
              <SfIcon name="lock" size={26} />
            </div>
            <h2>{t("portalUnavailableTitle")}</h2>
            <p className="sf-portal-error-copy">
              {locale === "vi"
                ? "Đường dẫn truy cập album riêng tư này có thể đã hết hạn, bị thu hồi hoặc phiên xem đã kết thúc."
                : "This private photo delivery link may have expired, been revoked, or your session has ended."}
            </p>
            <div className="sf-alert" role="alert">
              {error}
            </div>
            <p className="sf-muted" style={{ fontSize: "var(--sf-text-sm)" }}>
              {t("portalContactStudio")}
            </p>
          </section>
        ) : album ? (
          <div className="sf-stack" data-testid="portal-album-view">
            {/* Editorial Album Hero Header (photos & studio identity first) */}
            <section className="sf-portal-hero">
              <div className="sf-portal-hero-top">
                <div className="sf-portal-hero-text">
                  <div className="sf-schedule-title-line">
                    <h2 className="sf-portal-title" data-testid="portal-album-title">
                      {album.title}
                    </h2>
                    {deliveryStatus?.hasProductionJob && (
                      <StatusBadge
                        tone={statusTone(
                          deliveryStatus.isDelivered
                            ? "delivered"
                            : (deliveryStatus.productionStatus ?? "in_progress"),
                        )}
                        data-testid="portal-delivery-state"
                        data-status={
                          deliveryStatus.isDelivered
                            ? "DELIVERED"
                            : (deliveryStatus.productionStatus ?? "IN_PROGRESS").toUpperCase()
                        }
                      >
                        {statusLabel(
                          deliveryStatus.isDelivered
                            ? "delivered"
                            : (deliveryStatus.productionStatus ?? "in_progress"),
                        )}
                      </StatusBadge>
                    )}
                  </div>
                  {album.description && <p className="sf-portal-desc">{album.description}</p>}
                  <p className="sf-portal-meta sf-num">
                    <span>
                      {album.assets.length} {t("portalPhotosCount")}
                    </span>
                    <span aria-hidden="true">·</span>
                    <strong data-testid="portal-favorite-count" data-count={album.favoriteCount}>
                      {album.favoriteCount} {t("portalFavoritesCount")}
                    </strong>
                    <span aria-hidden="true">·</span>
                    <span>
                      {album.allowDownload ? t("portalDownloadsEnabled") : t("portalPreviewOnly")}
                    </span>
                  </p>
                </div>

                {/* Clean Gallery Actions */}
                <div className="sf-portal-controls">
                  <label className="sf-portal-fav-filter">
                    <input
                      type="checkbox"
                      data-testid="portal-filter-favorites"
                      checked={favoritesOnly}
                      onChange={(e) => setFavoritesOnly(e.target.checked)}
                    />
                    <span>{t("portalShowFavoritesOnly")}</span>
                  </label>
                  {album.allowDownload && (
                    <div className="sf-portal-zip-actions">
                      <Button
                        variant="secondary"
                        size="sm"
                        icon="heart"
                        data-testid="portal-download-favorites-zip"
                        disabled={zipBusy || album.favoriteCount === 0}
                        onClick={() => void handleDownloadZip("favorites")}
                      >
                        {zipBusy
                          ? "Đang nén…"
                          : `${t("portalDownloadFavoritesZip")} (${album.favoriteCount})`}
                      </Button>
                      <Button
                        variant="primary"
                        size="sm"
                        icon="download"
                        data-testid="portal-download-all-zip"
                        disabled={zipBusy || album.assets.length === 0}
                        onClick={() => void handleDownloadZip("all")}
                      >
                        {zipBusy ? "Đang nén…" : t("portalDownloadAllZip")}
                      </Button>
                    </div>
                  )}
                </div>
              </div>

              {zipError && (
                <AlertBanner tone="danger" message={zipError} testId="portal-zip-error" />
              )}
              {downloadStatus && (
                <AlertBanner
                  tone="success"
                  message={downloadStatus}
                  testId="portal-download-status"
                />
              )}
            </section>

            {/* Photograph-First Gallery Grid (no raw filenames or pixel dimensions!) */}
            {displayedAssets.length === 0 ? (
              <EmptyState
                icon="heart"
                title={
                  favoritesOnly
                    ? locale === "vi"
                      ? "Chưa có ảnh yêu thích nào được chọn"
                      : "No favorite photos selected yet"
                    : locale === "vi"
                      ? "Album hiện chưa có ảnh hiển thị"
                      : "No photos available in this album yet"
                }
                action={
                  favoritesOnly ? (
                    <Button variant="secondary" size="sm" onClick={() => setFavoritesOnly(false)}>
                      {locale === "vi" ? "Xem tất cả ảnh" : "Show all photos"}
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              <section className="sf-portal-gallery" data-testid="portal-gallery-grid">
                {displayedAssets.map((asset, idx) => (
                  <article
                    key={asset.id}
                    className={`sf-photo-tile${asset.isFavorite ? " sf-photo-tile-fav" : ""}`}
                    data-testid={`portal-photo-${asset.displayFilename}`}
                  >
                    <button
                      type="button"
                      className="sf-photo-frame-btn"
                      onClick={() => setSelectedAsset(asset)}
                      aria-label={`${t("portalPreview")} #${String(idx + 1).padStart(2, "0")}`}
                    >
                      <img
                        className="sf-photo-thumb"
                        src={`${apiBase}${asset.thumbnailUrl}`}
                        alt={`${album.title} — #${idx + 1}`}
                        loading="lazy"
                        crossOrigin="use-credentials"
                        referrerPolicy="no-referrer"
                      />
                    </button>
                    <div className="sf-photo-bar">
                      <span className="sf-photo-index sf-num">
                        #{String(idx + 1).padStart(2, "0")}
                      </span>
                      <div className="sf-photo-bar-actions">
                        <button
                          type="button"
                          className={`sf-photo-action-btn${asset.isFavorite ? " is-fav" : ""}`}
                          data-testid={`portal-fav-btn-${asset.displayFilename}`}
                          data-favorited={asset.isFavorite ? "true" : "false"}
                          aria-pressed={asset.isFavorite}
                          disabled={favoritingId === asset.id}
                          onClick={() => void handleToggleFavorite(asset)}
                        >
                          <SfIcon name={asset.isFavorite ? "heartFilled" : "heart"} size={15} />
                          <span>{asset.isFavorite ? t("portalFavorited") : t("portalFavorite")}</span>
                        </button>
                        <button
                          type="button"
                          className="sf-photo-action-btn"
                          data-testid={`portal-preview-btn-${asset.displayFilename}`}
                          aria-label={t("portalPreview")}
                          title={t("portalPreview")}
                          onClick={() => setSelectedAsset(asset)}
                        >
                          <SfIcon name="eye" size={16} />
                        </button>
                        {asset.canDownload && asset.downloadUrl && (
                          <button
                            type="button"
                            className="sf-photo-action-btn"
                            data-testid={`portal-download-btn-${asset.displayFilename}`}
                            aria-label={t("portalDownload")}
                            title={t("portalDownload")}
                            disabled={downloadingId === asset.id}
                            onClick={() => void handleDownloadAsset(asset)}
                          >
                            <SfIcon name="download" size={16} />
                          </button>
                        )}
                      </div>
                    </div>
                  </article>
                ))}
              </section>
            )}
          </div>
        ) : null}
      </main>

      {/* Clean Photographic Lightbox with Keyboard Esc / Arrow Navigation */}
      {selectedAsset && (
        <div
          className="sf-lightbox-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={album?.title ?? "Photo preview"}
          data-testid="portal-lightbox"
          onClick={(e) => {
            if (e.target === e.currentTarget) setSelectedAsset(null);
          }}
        >
          <div className="sf-lightbox-dialog">
            <div className="sf-lightbox-header">
              <span className="sf-num" style={{ fontWeight: 600 }}>
                {selectedIndex >= 0
                  ? `${selectedIndex + 1} / ${displayedAssets.length}`
                  : album?.title}
              </span>
              <div className="sf-row" style={{ gap: "0.45rem" }}>
                <Button
                  variant={selectedAsset.isFavorite ? "accent" : "secondary"}
                  size="sm"
                  icon={selectedAsset.isFavorite ? "heartFilled" : "heart"}
                  onClick={() => void handleToggleFavorite(selectedAsset)}
                >
                  {selectedAsset.isFavorite ? t("portalFavorited") : t("portalFavorite")}
                </Button>
                {selectedAsset.canDownload && selectedAsset.downloadUrl && (
                  <Button
                    variant="primary"
                    size="sm"
                    icon="download"
                    disabled={downloadingId === selectedAsset.id}
                    onClick={() => void handleDownloadAsset(selectedAsset)}
                  >
                    {locale === "vi" ? "Tải ảnh chất lượng gốc" : "Download Full Resolution"}
                  </Button>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  icon="close"
                  data-testid="portal-lightbox-close"
                  onClick={() => setSelectedAsset(null)}
                >
                  {t("portalClose")}
                </Button>
              </div>
            </div>
            <div className="sf-lightbox-stage">
              <img
                className="sf-lightbox-img"
                src={`${apiBase}${selectedAsset.previewUrl}`}
                alt={album ? `${album.title} — ${selectedIndex + 1}` : "Photo preview"}
                crossOrigin="use-credentials"
                referrerPolicy="no-referrer"
              />
            </div>
            {displayedAssets.length > 1 && (
              <div className="sf-lightbox-nav">
                <Button
                  variant="secondary"
                  size="sm"
                  icon="chevronLeft"
                  disabled={selectedIndex <= 0}
                  onClick={() =>
                    selectedIndex > 0 && setSelectedAsset(displayedAssets[selectedIndex - 1])
                  }
                >
                  {locale === "vi" ? "Ảnh trước" : "Previous"}
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  icon="chevronRight"
                  disabled={selectedIndex < 0 || selectedIndex >= displayedAssets.length - 1}
                  onClick={() =>
                    selectedIndex >= 0 &&
                    selectedIndex < displayedAssets.length - 1 &&
                    setSelectedAsset(displayedAssets[selectedIndex + 1])
                  }
                >
                  {locale === "vi" ? "Ảnh sau" : "Next"}
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
