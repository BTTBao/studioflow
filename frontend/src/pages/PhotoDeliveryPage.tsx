import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import type {
  CreatedAccessLinkDTO,
  CustomerItem,
  PhotoAlbumDTO,
  StudioFlowClient,
} from "../api/client";

import type { AlbumPrefillContext } from "../App";
import { useI18n } from "../i18n";

interface Props {
  client: StudioFlowClient;
  permissions: string[];
  prefillAlbumContext?: AlbumPrefillContext | null;
  onPrefillConsumed?: () => void;
  onBackToProduction?: () => void;
}

export function PhotoDeliveryPage({
  client,
  permissions,
  prefillAlbumContext,
  onPrefillConsumed,
  onBackToProduction,
}: Props) {
  const { t } = useI18n();
  const [albums, setAlbums] = useState<PhotoAlbumDTO[]>([]);
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [selectedAlbumId, setSelectedAlbumId] = useState<string>("");
  const [albumDetail, setAlbumDetail] = useState<PhotoAlbumDTO | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create album form
  const [customerId, setCustomerId] = useState(prefillAlbumContext?.customerId ?? "");
  const [title, setTitle] = useState(
    prefillAlbumContext && !prefillAlbumContext.albumId ? prefillAlbumContext.suggestedTitle : "",
  );
  const [description, setDescription] = useState("");
  const [allowDownload, setAllowDownload] = useState(true);

  // Upload photo state (B4: multi-file batch upload with previews & per-file results)
  const [uploadFiles, setUploadFiles] = useState<Array<{ file: File; previewUrl: string }>>([]);
  const [uploadVisible, setUploadVisible] = useState(true);
  const [uploadAllowDownload, setUploadAllowDownload] = useState(true);
  const [uploadProgress, setUploadProgress] = useState<string | null>(null);
  const [uploadReport, setUploadReport] = useState<
    Array<{ filename: string; ok: boolean; detail: string }>
  >([]);

  // B5: Draft album edit state
  const [editingAlbumDraft, setEditingAlbumDraft] = useState(false);
  const [editAlbumTitle, setEditAlbumTitle] = useState("");
  const [editAlbumDesc, setEditAlbumDesc] = useState("");
  const [editAlbumAllowDownload, setEditAlbumAllowDownload] = useState(true);

  // Access link creation state
  const [linkLabel, setLinkLabel] = useState("Customer Delivery Link");
  const [linkHours, setLinkHours] = useState("72");
  const [linkAllowDownload, setLinkAllowDownload] = useState(true);
  const [latestCreatedLink, setLatestCreatedLink] = useState<CreatedAccessLinkDTO | null>(null);

  const canWrite = permissions.includes("photo.album:write");
  const canPublish = permissions.includes("photo.album:publish");
  const canManageAccess = permissions.includes("photo.access:manage");

  const loadListAndCustomers = useCallback(async () => {
    try {
      const [albumsRes, custRes] = await Promise.all([
        client.listPhotoAlbums(100, 0),
        client.listCustomers(100, 0),
      ]);
      setAlbums(albumsRes.items);
      setCustomers(custRes.items);
      if (custRes.items.length > 0 && !customerId && !prefillAlbumContext) {
        setCustomerId(custRes.items[0].id);
      }
      if (albumsRes.items.length > 0 && !selectedAlbumId && !prefillAlbumContext?.albumId) {
        setSelectedAlbumId(albumsRes.items[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load photo albums.");
    }
  }, [client, customerId, prefillAlbumContext, selectedAlbumId]);

  const loadAlbumDetail = useCallback(
    async (albumId: string) => {
      if (!albumId) {
        setAlbumDetail(null);
        return;
      }
      try {
        const detail = await client.getPhotoAlbum(albumId);
        setAlbumDetail(detail);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load album detail.");
      }
    },
    [client],
  );

  useEffect(() => {
    void loadListAndCustomers();
  }, [loadListAndCustomers]);

  // Apply contextual prefill once customers/albums have loaded
  useEffect(() => {
    if (!prefillAlbumContext) return;
    if (customers.some((c) => c.id === prefillAlbumContext.customerId)) {
      setCustomerId(prefillAlbumContext.customerId);
    }
    if (prefillAlbumContext.albumId) {
      setSelectedAlbumId(prefillAlbumContext.albumId);
    } else if (prefillAlbumContext.suggestedTitle) {
      setTitle(prefillAlbumContext.suggestedTitle);
    }
    if (customers.length > 0) {
      onPrefillConsumed?.();
    }
  }, [customers, prefillAlbumContext, onPrefillConsumed]);

  useEffect(() => {
    if (selectedAlbumId) {
      void loadAlbumDetail(selectedAlbumId);
    }
  }, [selectedAlbumId, loadAlbumDetail]);

  async function handleCreateAlbum(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setLatestCreatedLink(null);
    if (!customerId) {
      setError("Please select a customer.");
      return;
    }
    try {
      const created = await client.createPhotoAlbum({
        customerId,
        title: title.trim(),
        description: description.trim() || null,
        allowFullResDownload: allowDownload,
      });
      setTitle("");
      setDescription("");
      setSelectedAlbumId(created.id);
      setAlbumDetail(created);
      setNotice(`Created draft photo album "${created.title}".`);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create photo album.");
    }
  }

  useEffect(() => {
    return () => {
      for (const entry of uploadFiles) {
        URL.revokeObjectURL(entry.previewUrl);
      }
    };
  }, [uploadFiles]);

  function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    for (const old of uploadFiles) {
      URL.revokeObjectURL(old.previewUrl);
    }
    const list = Array.from(e.target.files ?? []);
    setUploadFiles(list.map((file) => ({ file, previewUrl: URL.createObjectURL(file) })));
    setUploadReport([]);
  }

  async function handleUploadPhoto(e: FormEvent) {
    e.preventDefault();
    if (!albumDetail || uploadFiles.length === 0) return;
    setError(null);
    setNotice(null);
    setUploadReport([]);

    const results: Array<{ filename: string; ok: boolean; detail: string }> = [];
    let succeeded = 0;
    for (let i = 0; i < uploadFiles.length; i++) {
      const { file } = uploadFiles[i];
      setUploadProgress(`Uploading ${i + 1} / ${uploadFiles.length}: ${file.name}`);
      try {
        const uploaded = await client.uploadPhotoAsset(albumDetail.id, file, {
          isCustomerVisible: uploadVisible,
          allowDownload: uploadAllowDownload,
        });
        succeeded += 1;
        results.push({
          filename: uploaded.displayFilename,
          ok: true,
          detail: `${uploaded.width}×${uploaded.height}`,
        });
      } catch (err) {
        results.push({
          filename: file.name,
          ok: false,
          detail: err instanceof Error ? err.message : "Upload failed",
        });
      }
    }

    setUploadProgress(null);
    setUploadReport(results);
    for (const old of uploadFiles) {
      URL.revokeObjectURL(old.previewUrl);
    }
    setUploadFiles([]);

    const failed = results.length - succeeded;
    if (failed === 0) {
      setNotice(`Uploaded ${succeeded} photo(s) successfully.`);
    } else if (succeeded > 0) {
      setNotice(
        `Batch upload finished: ${succeeded} succeeded (preserved), ${failed} failed. Review details below.`,
      );
      setError(`${failed} file(s) failed validation or upload.`);
    } else {
      setError(results[0]?.detail ?? "Photo upload failed.");
    }
    await loadAlbumDetail(albumDetail.id);
    await loadListAndCustomers();
  }

  function startEditAlbumDraft() {
    if (!albumDetail || albumDetail.status !== "draft") return;
    setEditAlbumTitle(albumDetail.title);
    setEditAlbumDesc(albumDetail.description ?? "");
    setEditAlbumAllowDownload(albumDetail.allowFullResDownload);
    setEditingAlbumDraft(true);
  }

  async function handleSaveAlbumDraft(e: FormEvent) {
    e.preventDefault();
    if (!albumDetail || albumDetail.status !== "draft") return;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.updatePhotoAlbum(albumDetail.id, {
        title: editAlbumTitle.trim(),
        description: editAlbumDesc.trim() || null,
        allowFullResDownload: editAlbumAllowDownload,
      });
      setAlbumDetail(updated);
      setEditingAlbumDraft(false);
      setNotice(`Updated draft album "${updated.title}".`);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update draft album.");
    }
  }

  async function handleDeleteAsset(assetId: string) {
    if (!albumDetail) return;
    setError(null);
    setNotice(null);
    try {
      await client.deletePhotoAsset(albumDetail.id, assetId);
      setNotice("Removed unpublished photo asset.");
      await loadAlbumDetail(albumDetail.id);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove photo asset.");
    }
  }

  async function handlePublishAlbum() {
    if (!albumDetail) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.publishPhotoAlbum(albumDetail.id);
      setAlbumDetail(updated);
      setNotice(
        `Album "${updated.title}" published. Generate a customer delivery link below to grant access.`,
      );
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to publish album.");
    }
  }

  async function handleArchiveAlbum() {
    if (!albumDetail) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.archivePhotoAlbum(albumDetail.id);
      setAlbumDetail(updated);
      setNotice(`Album "${updated.title}" archived; customer access links are now inactive.`);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to archive album.");
    }
  }

  async function handleGenerateLink(e: FormEvent) {
    e.preventDefault();
    if (!albumDetail) return;
    setError(null);
    setNotice(null);
    try {
      const created = await client.createAlbumAccessLink(albumDetail.id, {
        label: linkLabel.trim() || null,
        expiresInHours: Number(linkHours) || 72,
        allowDownload: linkAllowDownload,
      });
      setLatestCreatedLink(created);
      setNotice("Customer delivery link generated (raw token shown once below).");
      await loadAlbumDetail(albumDetail.id);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate customer link.");
    }
  }

  async function handleRevokeLink(grantId: string) {
    if (!albumDetail) return;
    setError(null);
    setNotice(null);
    try {
      await client.revokeAlbumAccessLink(albumDetail.id, grantId);
      setNotice("Customer access link revoked immediately.");
      await loadAlbumDetail(albumDetail.id);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke access link.");
    }
  }

  return (
    <div className="sf-stack" data-testid="photo-delivery-page">
      {onBackToProduction && (
        <div className="sf-workflow-banner">
          <span className="sf-muted">
            Sau khi tải ảnh, phát hành và tạo link khách hàng, quay lại bảng Hậu kỳ để gắn album và
            hoàn tất giao ảnh.
          </span>
          <button
            type="button"
            data-testid="back-to-production-btn"
            onClick={onBackToProduction}
          >
            {t("btnBackToProduction")}
          </button>
        </div>
      )}
      <section className="sf-card">
        <h2>Album ảnh &amp; Giao khách hàng</h2>
        <p className="sf-muted">
          Tải ảnh hoàn thiện lên kho lưu trữ riêng tư của studio, phát hành album và cấp đường dẫn
          có thời hạn cho cổng nhận ảnh khách hàng.
        </p>
        {error && (
          <div className="sf-alert" role="alert" data-testid="photo-error">
            {error}
          </div>
        )}
        {notice && (
          <div className="sf-notice" data-testid="photo-notice">
            {notice}
          </div>
        )}

        {canWrite && (
          <form className="sf-inline-form" onSubmit={(e) => void handleCreateAlbum(e)}>
            <select
              aria-label="Album customer"
              data-testid="album-customer-select"
              value={customerId}
              onChange={(e) => setCustomerId(e.target.value)}
              required
            >
              <option value="">-- Select customer --</option>
              {customers.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.fullName} ({c.phone})
                </option>
              ))}
            </select>
            <input
              type="text"
              placeholder="Album title (e.g. Bridal Shoot 2027)"
              aria-label="Album title"
              data-testid="album-title-input"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              required
            />
            <input
              type="text"
              placeholder="Optional description"
              aria-label="Album description"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
            <label className="sf-row" style={{ gap: "0.35rem" }}>
              <input
                type="checkbox"
                checked={allowDownload}
                onChange={(e) => setAllowDownload(e.target.checked)}
              />
              Allow full-res downloads
            </label>
            <button type="submit" data-testid="create-album-btn">
              Create Album
            </button>
          </form>
        )}

        {albums.length === 0 ? (
          <p className="sf-muted">No photo delivery albums created yet.</p>
        ) : (
          <div className="sf-table-wrap">
            <table className="sf-table">
              <thead>
                <tr>
                  <th>Album</th>
                  <th>Customer</th>
                  <th>Status</th>
                  <th>Photos</th>
                  <th>Active Links</th>
                  <th>Select</th>
                </tr>
              </thead>
              <tbody>
                {albums.map((alb) => (
                  <tr key={alb.id} data-testid={`album-row-${alb.title}`}>
                    <td>{alb.title}</td>
                    <td>{alb.customerName}</td>
                    <td>
                      <span className="sf-badge">{alb.status}</span>
                    </td>
                    <td>{alb.assetCount}</td>
                    <td>{alb.activeGrantCount}</td>
                    <td>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedAlbumId(alb.id);
                          setLatestCreatedLink(null);
                        }}
                      >
                        Manage
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {albumDetail && (
        <section className="sf-card" data-testid="album-detail-panel">
          <div className="sf-card-header">
            <div>
              <h3>{albumDetail.title}</h3>
              <p className="sf-muted">
                Customer: {albumDetail.customerName} · Status:{" "}
                <strong data-testid="album-status-badge">{albumDetail.status}</strong>
              </p>
            </div>
            <div className="sf-row">
              {canWrite && albumDetail.status === "draft" && (
                <button
                  type="button"
                  data-testid="edit-album-draft-btn"
                  onClick={startEditAlbumDraft}
                >
                  Edit Draft
                </button>
              )}
              {canPublish && albumDetail.status === "draft" && (
                <button
                  type="button"
                  data-testid="publish-album-btn"
                  onClick={() => void handlePublishAlbum()}
                >
                  Publish Album
                </button>
              )}
              {canPublish && albumDetail.status === "published" && (
                <button
                  type="button"
                  data-testid="archive-album-btn"
                  onClick={() => void handleArchiveAlbum()}
                >
                  Archive Album
                </button>
              )}
            </div>
          </div>

          {editingAlbumDraft && albumDetail.status === "draft" && (
            <form
              className="sf-inline-form"
              style={{ marginTop: "0.75rem" }}
              data-testid="edit-album-draft-form"
              onSubmit={(e) => void handleSaveAlbumDraft(e)}
            >
              <input
                type="text"
                data-testid="edit-album-title-input"
                value={editAlbumTitle}
                onChange={(e) => setEditAlbumTitle(e.target.value)}
                required
              />
              <input
                type="text"
                data-testid="edit-album-desc-input"
                value={editAlbumDesc}
                onChange={(e) => setEditAlbumDesc(e.target.value)}
                placeholder="Album description"
              />
              <label className="sf-row" style={{ gap: "0.35rem" }}>
                <input
                  type="checkbox"
                  checked={editAlbumAllowDownload}
                  onChange={(e) => setEditAlbumAllowDownload(e.target.checked)}
                />
                Allow full-res downloads
              </label>
              <button type="submit" data-testid="save-album-draft-btn">
                Save Draft
              </button>
              <button type="button" onClick={() => setEditingAlbumDraft(false)}>
                Cancel
              </button>
            </form>
          )}

          {canWrite && albumDetail.status !== "archived" && (
            <div style={{ marginTop: "0.75rem" }}>
              <form
                className="sf-inline-form"
                onSubmit={(e) => void handleUploadPhoto(e)}
              >
                <input
                  type="file"
                  multiple
                  accept="image/jpeg,image/png,image/webp"
                  aria-label="Select photo files"
                  data-testid="photo-file-input"
                  onChange={handleFileChange}
                  required
                />
                <label className="sf-row" style={{ gap: "0.35rem" }}>
                  <input
                    type="checkbox"
                    data-testid="photo-visible-checkbox"
                    checked={uploadVisible}
                    onChange={(e) => setUploadVisible(e.target.checked)}
                  />
                  Customer visible
                </label>
                <label className="sf-row" style={{ gap: "0.35rem" }}>
                  <input
                    type="checkbox"
                    checked={uploadAllowDownload}
                    onChange={(e) => setUploadAllowDownload(e.target.checked)}
                  />
                  Allow download
                </label>
                <button
                  type="submit"
                  data-testid="upload-photo-btn"
                  disabled={uploadFiles.length === 0 || Boolean(uploadProgress)}
                >
                  {uploadProgress
                    ? uploadProgress
                    : uploadFiles.length > 1
                      ? `Upload ${uploadFiles.length} Photos`
                      : "Upload Photo"}
                </button>
              </form>

              {uploadFiles.length > 0 && (
                <div
                  className="sf-row"
                  style={{ gap: "0.5rem", flexWrap: "wrap", marginTop: "0.5rem" }}
                  data-testid="photo-batch-preview"
                >
                  {uploadFiles.map((entry, idx) => (
                    <div
                      key={`${entry.file.name}-${idx}`}
                      style={{
                        border: "1px solid var(--sf-border)",
                        borderRadius: "0.375rem",
                        padding: "0.35rem",
                        width: "110px",
                        fontSize: "0.75rem",
                      }}
                    >
                      <img
                        src={entry.previewUrl}
                        alt={entry.file.name}
                        style={{
                          width: "100%",
                          height: "70px",
                          objectFit: "cover",
                          borderRadius: "0.25rem",
                        }}
                      />
                      <div style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {entry.file.name}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {uploadReport.length > 0 && (
                <ul
                  style={{ marginTop: "0.5rem", fontSize: "0.85rem" }}
                  data-testid="photo-batch-report"
                >
                  {uploadReport.map((r, i) => (
                    <li key={`${r.filename}-${i}`}>
                      <strong>{r.filename}</strong>: {r.ok ? `OK (${r.detail})` : `FAILED (${r.detail})`}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <h4>Photos ({albumDetail.assets.length})</h4>
          {albumDetail.assets.length === 0 ? (
            <p className="sf-muted">No photos uploaded yet.</p>
          ) : (
            <div className="sf-table-wrap">
              <table className="sf-table">
                <thead>
                  <tr>
                    <th>Filename</th>
                    <th>Format</th>
                    <th>Dimensions</th>
                    <th>Visibility</th>
                    <th>Download</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {albumDetail.assets.map((asset) => (
                    <tr key={asset.id} data-testid={`asset-row-${asset.displayFilename}`}>
                      <td>{asset.displayFilename}</td>
                      <td>{asset.detectedMimeType}</td>
                      <td>
                        {asset.width}×{asset.height}
                      </td>
                      <td>
                        <span className="sf-badge">
                          {asset.isCustomerVisible ? "Customer Visible" : "Private / Internal"}
                        </span>
                      </td>
                      <td>{asset.allowDownload ? "Allowed" : "View only"}</td>
                      <td>
                        {canWrite &&
                          (albumDetail.status === "draft" || !asset.isCustomerVisible) && (
                            <button
                              type="button"
                              onClick={() => void handleDeleteAsset(asset.id)}
                            >
                              Remove
                            </button>
                          )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h4 style={{ marginTop: "1.25rem" }}>Customer Access Links</h4>
          {canManageAccess && albumDetail.status === "published" && (
            <form className="sf-inline-form" onSubmit={(e) => void handleGenerateLink(e)}>
              <input
                type="text"
                placeholder="Link label"
                aria-label="Access link label"
                value={linkLabel}
                onChange={(e) => setLinkLabel(e.target.value)}
              />
              <input
                type="number"
                min={1}
                max={2160}
                aria-label="Expires in hours"
                value={linkHours}
                onChange={(e) => setLinkHours(e.target.value)}
                style={{ width: "110px" }}
              />
              <label className="sf-row" style={{ gap: "0.35rem" }}>
                <input
                  type="checkbox"
                  checked={linkAllowDownload}
                  onChange={(e) => setLinkAllowDownload(e.target.checked)}
                />
                Permit downloads
              </label>
              <button type="submit" data-testid="generate-link-btn">
                Generate Customer Link
              </button>
            </form>
          )}

          {latestCreatedLink && (
            <div className="sf-notice" data-testid="generated-portal-link-box">
              <div>
                <strong>Customer Portal URL (shown once — copy &amp; share securely):</strong>
              </div>
              <div className="sf-row" style={{ gap: "0.5rem", marginTop: "0.35rem", flexWrap: "wrap" }}>
                <a
                  href={latestCreatedLink.portalPath}
                  target="_blank"
                  rel="noreferrer noopener"
                  data-testid="generated-portal-link"
                  style={{ wordBreak: "break-all" }}
                >
                  {`${window.location.origin}${latestCreatedLink.portalPath}`}
                </a>
                <button
                  type="button"
                  data-testid="copy-portal-link-btn"
                  onClick={() => {
                    const fullUrl = `${window.location.origin}${latestCreatedLink.portalPath}`;
                    void navigator.clipboard
                      ?.writeText(fullUrl)
                      .then(() => setNotice("Customer portal link copied to clipboard."))
                      .catch(() => setNotice("Copy failed — select and copy the link manually."));
                  }}
                >
                  Copy Portal Link
                </button>
              </div>
            </div>
          )}

          {albumDetail.accessGrants.length === 0 ? (
            <p className="sf-muted">
              No customer access links generated yet. Publishing an album does not automatically
              grant customer access.
            </p>
          ) : (
            <div className="sf-table-wrap">
              <table className="sf-table">
                <thead>
                  <tr>
                    <th>Label</th>
                    <th>Status</th>
                    <th>Downloads</th>
                    <th>Expires</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {albumDetail.accessGrants.map((grant) => (
                    <tr key={grant.id} data-testid={`grant-row-${grant.isActive ? "active" : "revoked"}`}>
                      <td>{grant.label || "Delivery Link"}</td>
                      <td>
                        <span className="sf-badge">
                          {grant.isActive ? "Active" : grant.revokedAt ? "Revoked" : "Expired"}
                        </span>
                      </td>
                      <td>{grant.allowDownload ? "Allowed" : "View only"}</td>
                      <td>{new Date(grant.expiresAt).toLocaleString()}</td>
                      <td>
                        {canManageAccess && grant.isActive && (
                          <button
                            type="button"
                            data-testid="revoke-link-btn"
                            onClick={() => void handleRevokeLink(grant.id)}
                          >
                            Revoke Link
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <h4 style={{ marginTop: "1.25rem" }}>Delivery &amp; Download History</h4>
          {albumDetail.recentEvents.length === 0 ? (
            <p className="sf-muted">No delivery events yet.</p>
          ) : (
            <div className="sf-table-wrap">
              <table className="sf-table">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Event</th>
                    <th>Actor</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {albumDetail.recentEvents.map((ev) => (
                    <tr key={ev.id} data-testid={`delivery-event-${ev.eventType}`}>
                      <td>{new Date(ev.occurredAt).toLocaleString()}</td>
                      <td>
                        <code>{ev.eventType}</code>
                      </td>
                      <td>{ev.actorType}</td>
                      <td>{ev.details ?? "-"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
