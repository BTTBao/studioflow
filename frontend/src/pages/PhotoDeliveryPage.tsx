import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import type {
  CreatedAccessLinkDTO,
  CustomerItem,
  PhotoAlbumDTO,
  StudioFlowClient,
} from "../api/client";
import type { AlbumPrefillContext } from "../App";
import {
  AlertBanner,
  Button,
  Card,
  EmptyState,
  SectionHeader,
  SkeletonLines,
  StatusBadge,
  statusTone,
} from "../components/ui/Primitives";
import { useI18n } from "../i18n";
import { formatTenantDisplayDateTime } from "../utils/dates";

interface Props {
  client: StudioFlowClient;
  permissions: string[];
  prefillAlbumContext?: AlbumPrefillContext | null;
  onPrefillConsumed?: () => void;
  onBackToProduction?: () => void;
}

const DELIVERY_EVENT_LABELS: Record<string, string> = {
  album_created: "Tạo album",
  album_published: "Phát hành album",
  album_archived: "Lưu trữ album",
  asset_uploaded: "Tải ảnh lên",
  asset_deleted: "Xóa ảnh",
  access_granted: "Tạo link khách hàng",
  access_revoked: "Thu hồi link truy cập",
  asset_downloaded: "Khách tải ảnh gốc",
  portal_viewed: "Khách mở album",
  zip_downloaded: "Khách tải tệp ZIP",
};

interface UploadReportItem {
  filename: string;
  ok: boolean;
  detail: string;
  file?: File;
}

export function PhotoDeliveryPage({
  client,
  permissions,
  prefillAlbumContext,
  onPrefillConsumed,
  onBackToProduction,
}: Props) {
  const { locale, t } = useI18n();
  const [albums, setAlbums] = useState<PhotoAlbumDTO[]>([]);
  const [customers, setCustomers] = useState<CustomerItem[]>([]);
  const [selectedAlbumId, setSelectedAlbumId] = useState<string>("");
  const [albumDetail, setAlbumDetail] = useState<PhotoAlbumDTO | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create album form
  const [customerId, setCustomerId] = useState(prefillAlbumContext?.customerId ?? "");
  const [title, setTitle] = useState(
    prefillAlbumContext && !prefillAlbumContext.albumId ? prefillAlbumContext.suggestedTitle : "",
  );
  const [description, setDescription] = useState("");
  const [allowDownload, setAllowDownload] = useState(true);
  const [creating, setCreating] = useState(false);

  // Multi-file batch upload with progress bar & partial failure retry
  const [uploadFiles, setUploadFiles] = useState<Array<{ file: File; previewUrl: string }>>([]);
  const [uploadVisible, setUploadVisible] = useState(true);
  const [uploadAllowDownload, setUploadAllowDownload] = useState(true);
  const [uploadProgress, setUploadProgress] = useState<{
    current: number;
    total: number;
    filename: string;
  } | null>(null);
  const [uploadReport, setUploadReport] = useState<UploadReportItem[]>([]);

  // Draft album edit
  const [editingAlbumDraft, setEditingAlbumDraft] = useState(false);
  const [editAlbumTitle, setEditAlbumTitle] = useState("");
  const [editAlbumDesc, setEditAlbumDesc] = useState("");
  const [editAlbumAllowDownload, setEditAlbumAllowDownload] = useState(true);

  // Access link creation
  const [linkLabel, setLinkLabel] = useState("Link nhận ảnh khách hàng");
  const [linkHours, setLinkHours] = useState("72");
  const [linkAllowDownload, setLinkAllowDownload] = useState(true);
  const [latestCreatedLink, setLatestCreatedLink] = useState<CreatedAccessLinkDTO | null>(null);

  const canWrite = permissions.includes("photo.album:write");
  const canPublish = permissions.includes("photo.album:publish");
  const canManageAccess = permissions.includes("photo.access:manage");

  const loadListAndCustomers = useCallback(async () => {
    setLoading(true);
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
      setError(err instanceof Error ? err.message : "Không thể tải danh sách album ảnh.");
    } finally {
      setLoading(false);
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
        setError(err instanceof Error ? err.message : "Không thể tải chi tiết album.");
      }
    },
    [client],
  );

  useEffect(() => {
    void loadListAndCustomers();
  }, [loadListAndCustomers]);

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

  useEffect(() => {
    return () => {
      for (const entry of uploadFiles) {
        URL.revokeObjectURL(entry.previewUrl);
      }
    };
  }, [uploadFiles]);

  async function handleCreateAlbum(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    setLatestCreatedLink(null);
    if (!customerId) {
      setError("Vui lòng chọn khách hàng cho album.");
      return;
    }
    setCreating(true);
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
      setNotice(`Đã tạo album nháp "${created.title}".`);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo album ảnh.");
    } finally {
      setCreating(false);
    }
  }

  function handleFileChange(e: ChangeEvent<HTMLInputElement>) {
    for (const old of uploadFiles) {
      URL.revokeObjectURL(old.previewUrl);
    }
    const list = Array.from(e.target.files ?? []);
    setUploadFiles(list.map((file) => ({ file, previewUrl: URL.createObjectURL(file) })));
    setUploadReport([]);
  }

  async function runBatchUpload(filesToUpload: File[]) {
    if (!albumDetail || filesToUpload.length === 0) return;
    setError(null);
    setNotice(null);
    setUploadReport([]);

    const results: UploadReportItem[] = [];
    let succeeded = 0;
    for (let i = 0; i < filesToUpload.length; i++) {
      const file = filesToUpload[i];
      setUploadProgress({ current: i + 1, total: filesToUpload.length, filename: file.name });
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
          detail: err instanceof Error ? err.message : "Tải lên thất bại",
          file,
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
      setNotice(`Đã tải lên thành công ${succeeded} ảnh.`);
    } else if (succeeded > 0) {
      setNotice(
        `Hoàn tất tải theo lô: ${succeeded} ảnh thành công (đã lưu), ${failed} ảnh lỗi. Bạn có thể thử tải lại các ảnh lỗi bên dưới.`,
      );
      setError(`${failed} ảnh không thể tải lên.`);
    } else {
      setError(results[0]?.detail ?? "Tải ảnh lên thất bại.");
    }
    await loadAlbumDetail(albumDetail.id);
    await loadListAndCustomers();
  }

  async function handleUploadPhoto(e: FormEvent) {
    e.preventDefault();
    await runBatchUpload(uploadFiles.map((entry) => entry.file));
  }

  async function handleRetryFailedUploads() {
    const failedFiles = uploadReport.filter((r) => !r.ok && r.file).map((r) => r.file!);
    if (failedFiles.length > 0) {
      await runBatchUpload(failedFiles);
    }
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
      setNotice(`Đã cập nhật album nháp "${updated.title}".`);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật album nháp.");
    }
  }

  async function handleDeleteAsset(assetId: string) {
    if (!albumDetail) return;
    setError(null);
    setNotice(null);
    try {
      await client.deletePhotoAsset(albumDetail.id, assetId);
      setNotice("Đã xóa ảnh khỏi album.");
      await loadAlbumDetail(albumDetail.id);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xóa ảnh.");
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
        `Đã phát hành album "${updated.title}". Tạo đường dẫn nhận ảnh bên dưới để gửi cho khách hàng.`,
      );
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể phát hành album.");
    }
  }

  async function handleArchiveAlbum() {
    if (!albumDetail) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.archivePhotoAlbum(albumDetail.id);
      setAlbumDetail(updated);
      setNotice(
        `Đã lưu trữ album "${updated.title}". Các đường dẫn truy cập trước đó đã ngừng hoạt động.`,
      );
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể lưu trữ album.");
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
      setNotice("Đã tạo đường dẫn nhận ảnh cho khách hàng (đường dẫn chỉ hiển thị một lần bên dưới).");
      await loadAlbumDetail(albumDetail.id);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạo đường dẫn nhận ảnh.");
    }
  }

  async function handleRevokeLink(grantId: string) {
    if (!albumDetail) return;
    setError(null);
    setNotice(null);
    try {
      await client.revokeAlbumAccessLink(albumDetail.id, grantId);
      setNotice("Đã thu hồi đường dẫn truy cập khách hàng ngay lập tức.");
      await loadAlbumDetail(albumDetail.id);
      await loadListAndCustomers();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể thu hồi đường dẫn.");
    }
  }

  const failedReportCount = uploadReport.filter((r) => !r.ok && r.file).length;

  return (
    <section className="sf-stack" data-testid="photo-delivery-page">
      <header className="sf-page-header">
        <div className="sf-page-header-main">
          <h2>{locale === "vi" ? "Album ảnh & Giao khách hàng" : "Photo Albums & Delivery"}</h2>
          <p className="sf-page-subtitle">
            {locale === "vi"
              ? "Tải ảnh hoàn thiện lên kho riêng tư, phát hành album và cấp đường dẫn có thời hạn cho khách hàng."
              : "Upload finished photos to private storage, publish albums, and issue time-limited client links."}
          </p>
        </div>
        <div className="sf-page-header-actions">
          {onBackToProduction && (
            <Button
              variant="secondary"
              size="sm"
              icon="chevronLeft"
              data-testid="back-to-production-btn"
              onClick={onBackToProduction}
            >
              {locale === "vi" ? "Quay lại Hậu kỳ" : "Back to Production"}
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            icon="refresh"
            onClick={() => void loadListAndCustomers()}
            disabled={loading}
          >
            {t("refresh")}
          </Button>
        </div>
      </header>

      {error && <AlertBanner tone="danger" message={error} testId="photo-error" />}
      {notice && <AlertBanner tone="success" message={notice} testId="photo-notice" />}

      {/* Create Album Card */}
      {canWrite && (
        <Card>
          <SectionHeader
            title={locale === "vi" ? "Tạo album giao ảnh mới" : "Create Delivery Album"}
          />
          <form className="sf-stack" onSubmit={(e) => void handleCreateAlbum(e)}>
            <div className="sf-form-grid-3">
              <label>
                <span>
                  {locale === "vi" ? "Khách hàng" : "Customer"}{" "}
                  <span className="sf-req" aria-hidden="true">*</span>
                </span>
                <select
                  aria-label="Album customer"
                  data-testid="album-customer-select"
                  value={customerId}
                  onChange={(e) => setCustomerId(e.target.value)}
                  required
                >
                  <option value="">
                    {locale === "vi" ? "Chọn khách hàng…" : "Select customer…"}
                  </option>
                  {customers.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.fullName} ({c.phone})
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>
                  {locale === "vi" ? "Tên album" : "Album title"}{" "}
                  <span className="sf-req" aria-hidden="true">*</span>
                </span>
                <input
                  type="text"
                  placeholder={
                    locale === "vi" ? "VD: Album Cưới Minh Anh…" : "e.g. Bridal Shoot 2027…"
                  }
                  aria-label="Album title"
                  data-testid="album-title-input"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  required
                />
              </label>
              <label>
                {locale === "vi" ? "Mô tả ngắn (tùy chọn)" : "Description (optional)"}
                <input
                  type="text"
                  placeholder={
                    locale === "vi" ? "VD: Bộ ảnh studio ánh sáng tự nhiên…" : "Optional description…"
                  }
                  aria-label="Album description"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </label>
            </div>
            <div className="sf-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
              <label className="sf-check-chip">
                <input
                  type="checkbox"
                  checked={allowDownload}
                  onChange={(e) => setAllowDownload(e.target.checked)}
                />
                <span>
                  {locale === "vi"
                    ? "Cho phép khách tải ảnh chất lượng gốc"
                    : "Allow full-resolution downloads"}
                </span>
              </label>
              <Button
                type="submit"
                variant="primary"
                icon="plus"
                data-testid="create-album-btn"
                disabled={creating}
              >
                {creating
                  ? locale === "vi"
                    ? "Đang tạo…"
                    : "Creating…"
                  : locale === "vi"
                    ? "Tạo album"
                    : "Create Album"}
              </Button>
            </div>
          </form>
        </Card>
      )}

      {/* Albums List */}
      <Card>
        <SectionHeader
          title={locale === "vi" ? "Danh sách album" : "Studio Albums"}
          count={albums.length}
        />
        {loading && albums.length === 0 ? (
          <SkeletonLines rows={2} label={t("loadingMetrics")} />
        ) : albums.length === 0 ? (
          <EmptyState
            icon="camera"
            title={locale === "vi" ? "Chưa có album ảnh nào" : "No photo albums created yet"}
            description={
              locale === "vi"
                ? "Tạo album mới phía trên để bắt đầu tải ảnh và gửi cho khách hàng."
                : "Create an album above to upload finished photos and share with customers."
            }
          />
        ) : (
          <div className="sf-table-wrap">
            <table className="sf-table">
              <thead>
                <tr>
                  <th>{locale === "vi" ? "Tên album" : "Album"}</th>
                  <th>{locale === "vi" ? "Khách hàng" : "Customer"}</th>
                  <th>{locale === "vi" ? "Trạng thái" : "Status"}</th>
                  <th className="sf-hide-xs">{locale === "vi" ? "Số ảnh" : "Photos"}</th>
                  <th className="sf-hide-xs">{locale === "vi" ? "Link mở" : "Active Links"}</th>
                  <th>{locale === "vi" ? "Thao tác" : "Select"}</th>
                </tr>
              </thead>
              <tbody>
                {albums.map((alb) => (
                  <tr
                    key={alb.id}
                    className={alb.id === selectedAlbumId ? "sf-row-selected" : undefined}
                    data-testid={`album-row-${alb.title}`}
                  >
                    <td>
                      <strong>{alb.title}</strong>
                    </td>
                    <td>{alb.customerName}</td>
                    <td>
                      <StatusBadge tone={statusTone(alb.status)}>{alb.status}</StatusBadge>
                    </td>
                    <td className="sf-num sf-hide-xs">{alb.assetCount}</td>
                    <td className="sf-num sf-hide-xs">{alb.activeGrantCount}</td>
                    <td>
                      <Button
                        variant={alb.id === selectedAlbumId ? "primary" : "secondary"}
                        size="sm"
                        onClick={() => {
                          setSelectedAlbumId(alb.id);
                          setLatestCreatedLink(null);
                        }}
                      >
                        {locale === "vi" ? "Quản lý" : "Manage"}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {/* Active Album Workspace */}
      {albumDetail && (
        <Card data-testid="album-detail-panel">
          <div className="sf-wf-card-head" style={{ padding: "0 0 1rem 0" }}>
            <div className="sf-wf-card-identity">
              <div className="sf-schedule-title-line">
                <h3>{albumDetail.title}</h3>
                <StatusBadge
                  tone={statusTone(albumDetail.status)}
                  data-testid="album-status-badge"
                >
                  {albumDetail.status}
                </StatusBadge>
              </div>
              <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                {locale === "vi" ? "Khách hàng:" : "Customer:"}{" "}
                <strong>{albumDetail.customerName}</strong>
                {albumDetail.description ? ` · ${albumDetail.description}` : ""}
              </p>
            </div>
            <div className="sf-wf-card-actions">
              {canWrite && albumDetail.status === "draft" && (
                <Button
                  variant="secondary"
                  size="sm"
                  data-testid="edit-album-draft-btn"
                  onClick={startEditAlbumDraft}
                >
                  {locale === "vi" ? "Sửa nháp" : "Edit Draft"}
                </Button>
              )}
              {canPublish && albumDetail.status === "draft" && (
                <Button
                  variant="primary"
                  size="sm"
                  icon="checkCircle"
                  data-testid="publish-album-btn"
                  onClick={() => void handlePublishAlbum()}
                >
                  {locale === "vi" ? "Phát hành album" : "Publish Album"}
                </Button>
              )}
              {canPublish && albumDetail.status === "published" && (
                <Button
                  variant="danger"
                  size="sm"
                  data-testid="archive-album-btn"
                  onClick={() => void handleArchiveAlbum()}
                >
                  {locale === "vi" ? "Lưu trữ album" : "Archive Album"}
                </Button>
              )}
            </div>
          </div>

          {editingAlbumDraft && albumDetail.status === "draft" && (
            <form
              className="sf-quick-customer-box sf-stack"
              style={{ marginTop: "0.9rem" }}
              data-testid="edit-album-draft-form"
              onSubmit={(e) => void handleSaveAlbumDraft(e)}
            >
              <div className="sf-form-grid-2">
                <label>
                  {locale === "vi" ? "Tên album" : "Album title"}
                  <input
                    type="text"
                    data-testid="edit-album-title-input"
                    value={editAlbumTitle}
                    onChange={(e) => setEditAlbumTitle(e.target.value)}
                    required
                  />
                </label>
                <label>
                  {locale === "vi" ? "Mô tả album" : "Description"}
                  <input
                    type="text"
                    data-testid="edit-album-desc-input"
                    value={editAlbumDesc}
                    onChange={(e) => setEditAlbumDesc(e.target.value)}
                    placeholder={locale === "vi" ? "Mô tả ngắn…" : "Album description…"}
                  />
                </label>
              </div>
              <div className="sf-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                <label className="sf-check-chip">
                  <input
                    type="checkbox"
                    checked={editAlbumAllowDownload}
                    onChange={(e) => setEditAlbumAllowDownload(e.target.checked)}
                  />
                  <span>
                    {locale === "vi" ? "Cho phép tải ảnh gốc" : "Allow full-res downloads"}
                  </span>
                </label>
                <div className="sf-row" style={{ gap: "0.45rem" }}>
                  <Button type="submit" variant="primary" size="sm" data-testid="save-album-draft-btn">
                    {locale === "vi" ? "Lưu thay đổi" : "Save Draft"}
                  </Button>
                  <Button variant="secondary" size="sm" onClick={() => setEditingAlbumDraft(false)}>
                    {locale === "vi" ? "Hủy" : "Cancel"}
                  </Button>
                </div>
              </div>
            </form>
          )}

          {/* Batch Upload Section with Progress & Retry */}
          {canWrite && albumDetail.status !== "archived" && (
            <div className="sf-upload-box">
              <form className="sf-stack" onSubmit={(e) => void handleUploadPhoto(e)}>
                <div className="sf-row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                  <label className="sf-wf-grow-label">
                    <span>
                      {locale === "vi"
                        ? "Chọn ảnh tải lên (JPEG, PNG, WebP — hỗ trợ nhiều ảnh)"
                        : "Select photos (JPEG, PNG, WebP — multi-file supported)"}
                    </span>
                    <input
                      type="file"
                      multiple
                      accept="image/jpeg,image/png,image/webp"
                      aria-label="Select photo files"
                      data-testid="photo-file-input"
                      onChange={handleFileChange}
                      required
                    />
                  </label>
                  <Button
                    type="submit"
                    variant="primary"
                    size="sm"
                    icon="upload"
                    data-testid="upload-photo-btn"
                    disabled={uploadFiles.length === 0 || Boolean(uploadProgress)}
                  >
                    {uploadProgress
                      ? `${uploadProgress.current}/${uploadProgress.total}…`
                      : uploadFiles.length > 1
                        ? locale === "vi"
                          ? `Tải lên ${uploadFiles.length} ảnh`
                          : `Upload ${uploadFiles.length} Photos`
                        : locale === "vi"
                          ? "Tải ảnh lên"
                          : "Upload Photo"}
                  </Button>
                </div>
                <div className="sf-row" style={{ gap: "0.75rem" }}>
                  <label className="sf-check-chip">
                    <input
                      type="checkbox"
                      data-testid="photo-visible-checkbox"
                      checked={uploadVisible}
                      onChange={(e) => setUploadVisible(e.target.checked)}
                    />
                    <span>
                      {locale === "vi" ? "Hiển thị cho khách hàng" : "Customer visible"}
                    </span>
                  </label>
                  <label className="sf-check-chip">
                    <input
                      type="checkbox"
                      checked={uploadAllowDownload}
                      onChange={(e) => setUploadAllowDownload(e.target.checked)}
                    />
                    <span>{locale === "vi" ? "Cho phép tải ảnh" : "Allow download"}</span>
                  </label>
                </div>
              </form>

              {uploadProgress && (
                <div style={{ marginTop: "0.65rem" }} role="status" aria-live="polite">
                  <div className="sf-wf-subhead" style={{ marginBottom: "0.3rem" }}>
                    <span>
                      {locale === "vi" ? "Đang tải lên:" : "Uploading:"} {uploadProgress.filename}
                    </span>
                    <span className="sf-num">
                      {uploadProgress.current} / {uploadProgress.total}
                    </span>
                  </div>
                  <div className="sf-progress-track">
                    <div
                      className="sf-progress-fill"
                      style={{
                        width: `${Math.round((uploadProgress.current / uploadProgress.total) * 100)}%`,
                      }}
                    />
                  </div>
                </div>
              )}

              {uploadFiles.length > 0 && (
                <div className="sf-upload-preview-grid" data-testid="photo-batch-preview">
                  {uploadFiles.map((entry, idx) => (
                    <div key={`${entry.file.name}-${idx}`} className="sf-upload-preview-item">
                      <img src={entry.previewUrl} alt={entry.file.name} />
                      <span>{entry.file.name}</span>
                    </div>
                  ))}
                </div>
              )}

              {uploadReport.length > 0 && (
                <div style={{ marginTop: "0.65rem" }}>
                  <ul className="sf-ed-list" data-testid="photo-batch-report">
                    {uploadReport.map((r, i) => (
                      <li key={`${r.filename}-${i}`} className="sf-ed-row">
                        <div className="sf-ed-row-main">
                          <div className="sf-schedule-title-line">
                            <strong>{r.filename}</strong>
                            <StatusBadge tone={r.ok ? "success" : "danger"}>
                              {r.ok ? "Thành công" : "Thất bại"}
                            </StatusBadge>
                          </div>
                          <span className="sf-attention-detail">{r.detail}</span>
                        </div>
                      </li>
                    ))}
                  </ul>
                  {failedReportCount > 0 && (
                    <div style={{ marginTop: "0.5rem" }}>
                      <Button
                        variant="secondary"
                        size="sm"
                        icon="refresh"
                        onClick={() => void handleRetryFailedUploads()}
                      >
                        {locale === "vi"
                          ? `Thử tải lại ${failedReportCount} ảnh lỗi`
                          : `Retry ${failedReportCount} failed upload(s)`}
                      </Button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Uploaded Assets */}
          <div style={{ marginTop: "1.15rem" }}>
            <SectionHeader
              title={locale === "vi" ? "Ảnh trong album" : "Album Photos"}
              count={albumDetail.assets.length}
            />
            {albumDetail.assets.length === 0 ? (
              <EmptyState
                icon="camera"
                title={locale === "vi" ? "Chưa có ảnh nào được tải lên" : "No photos uploaded yet"}
              />
            ) : (
              <div className="sf-table-wrap">
                <table className="sf-table">
                  <thead>
                    <tr>
                      <th>{locale === "vi" ? "Tên tệp" : "Filename"}</th>
                      <th className="sf-hide-xs">{locale === "vi" ? "Định dạng" : "Format"}</th>
                      <th>{locale === "vi" ? "Hiển thị" : "Visibility"}</th>
                      <th className="sf-hide-xs">{locale === "vi" ? "Tải gốc" : "Download"}</th>
                      <th>{locale === "vi" ? "Thao tác" : "Action"}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {albumDetail.assets.map((asset) => (
                      <tr key={asset.id} data-testid={`asset-row-${asset.displayFilename}`}>
                        <td>{asset.displayFilename}</td>
                        <td className="sf-muted sf-hide-xs">{asset.detectedMimeType}</td>
                        <td>
                          <StatusBadge tone={asset.isCustomerVisible ? "success" : "neutral"}>
                            {asset.isCustomerVisible
                              ? locale === "vi"
                                ? "Khách xem được"
                                : "Customer Visible"
                              : locale === "vi"
                                ? "Nội bộ studio"
                                : "Internal Only"}
                          </StatusBadge>
                        </td>
                        <td className="sf-muted sf-hide-xs">
                          {asset.allowDownload
                            ? locale === "vi"
                              ? "Cho phép"
                              : "Allowed"
                            : locale === "vi"
                              ? "Chỉ xem"
                              : "View only"}
                        </td>
                        <td>
                          {canWrite &&
                            (albumDetail.status === "draft" || !asset.isCustomerVisible) && (
                              <Button
                                variant="danger"
                                size="sm"
                                onClick={() => void handleDeleteAsset(asset.id)}
                              >
                                {locale === "vi" ? "Xóa" : "Remove"}
                              </Button>
                            )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Customer Access Links */}
          <div style={{ marginTop: "1.35rem" }}>
            <SectionHeader
              title={locale === "vi" ? "Đường dẫn nhận ảnh khách hàng" : "Customer Access Links"}
              count={albumDetail.accessGrants.length}
              subtitle={
                locale === "vi"
                  ? "Phát hành album không tự động mở công khai — chỉ khách hàng có đường dẫn hợp lệ mới xem được."
                  : "Publishing an album does not expose it publicly — generate a time-limited link below."
              }
            />

            {canManageAccess && albumDetail.status === "published" && (
              <form
                className="sf-link-create-grid"
                style={{ marginBottom: "0.9rem" }}
                onSubmit={(e) => void handleGenerateLink(e)}
              >
                <label>
                  {locale === "vi" ? "Nhãn đường dẫn" : "Link label"}
                  <input
                    type="text"
                    placeholder="VD: Link giao ảnh khách hàng…"
                    aria-label="Access link label"
                    value={linkLabel}
                    onChange={(e) => setLinkLabel(e.target.value)}
                  />
                </label>
                <label>
                  {locale === "vi" ? "Hiệu lực (giờ)" : "Expires (hours)"}
                  <input
                    type="number"
                    min={1}
                    max={2160}
                    aria-label="Expires in hours"
                    value={linkHours}
                    onChange={(e) => setLinkHours(e.target.value)}
                  />
                </label>
                <label className="sf-check-chip" style={{ alignSelf: "end", minHeight: "38px" }}>
                  <input
                    type="checkbox"
                    checked={linkAllowDownload}
                    onChange={(e) => setLinkAllowDownload(e.target.checked)}
                  />
                  <span>{locale === "vi" ? "Cho phép tải gốc" : "Permit downloads"}</span>
                </label>
                <Button type="submit" variant="primary" size="sm" data-testid="generate-link-btn">
                  {locale === "vi" ? "Tạo link khách hàng" : "Generate Link"}
                </Button>
              </form>
            )}

            {latestCreatedLink && (
              <div
                className="sf-notice sf-stack"
                style={{ gap: "0.5rem", marginBottom: "0.9rem" }}
                data-testid="generated-portal-link-box"
              >
                <strong>
                  {locale === "vi"
                    ? "Đường dẫn nhận ảnh (chỉ hiển thị 1 lần — hãy sao chép gửi khách):"
                    : "Customer Portal URL (shown once — copy & share securely):"}
                </strong>
                <div className="sf-row" style={{ gap: "0.5rem", alignItems: "center" }}>
                  <a
                    href={latestCreatedLink.portalPath}
                    target="_blank"
                    rel="noreferrer noopener"
                    data-testid="generated-portal-link"
                    style={{ wordBreak: "break-all", fontSize: "var(--sf-text-xs)" }}
                  >
                    {`${window.location.origin}${latestCreatedLink.portalPath}`}
                  </a>
                  <Button
                    variant="secondary"
                    size="sm"
                    icon="copy"
                    data-testid="copy-portal-link-btn"
                    onClick={() => {
                      const fullUrl = `${window.location.origin}${latestCreatedLink.portalPath}`;
                      void navigator.clipboard
                        ?.writeText(fullUrl)
                        .then(() => setNotice("Đã sao chép đường dẫn nhận ảnh vào bộ nhớ tạm."))
                        .catch(() =>
                          setNotice("Không thể tự động sao chép — vui lòng chọn và sao chép thủ công."),
                        );
                    }}
                  >
                    {locale === "vi" ? "Sao chép link" : "Copy Link"}
                  </Button>
                </div>
              </div>
            )}

            {albumDetail.accessGrants.length === 0 ? (
              <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                {locale === "vi"
                  ? "Chưa có đường dẫn nào được tạo."
                  : "No customer access links generated yet."}
              </p>
            ) : (
              <div className="sf-table-wrap">
                <table className="sf-table">
                  <thead>
                    <tr>
                      <th>{locale === "vi" ? "Nhãn" : "Label"}</th>
                      <th>{locale === "vi" ? "Trạng thái" : "Status"}</th>
                      <th className="sf-hide-xs">{locale === "vi" ? "Tải ảnh" : "Downloads"}</th>
                      <th className="sf-hide-xs">{locale === "vi" ? "Hết hạn" : "Expires"}</th>
                      <th>{locale === "vi" ? "Thao tác" : "Action"}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {albumDetail.accessGrants.map((grant) => (
                      <tr
                        key={grant.id}
                        data-testid={`grant-row-${grant.isActive ? "active" : "revoked"}`}
                      >
                        <td>{grant.label || "Link giao ảnh"}</td>
                        <td>
                          <StatusBadge
                            tone={grant.isActive ? "success" : grant.revokedAt ? "danger" : "neutral"}
                          >
                            {grant.isActive
                              ? locale === "vi"
                                ? "Đang hoạt động"
                                : "Active"
                              : grant.revokedAt
                                ? locale === "vi"
                                  ? "Đã thu hồi"
                                  : "Revoked"
                                : locale === "vi"
                                  ? "Đã hết hạn"
                                  : "Expired"}
                          </StatusBadge>
                        </td>
                        <td className="sf-muted sf-hide-xs">
                          {grant.allowDownload
                            ? locale === "vi"
                              ? "Cho phép"
                              : "Allowed"
                            : locale === "vi"
                              ? "Chỉ xem"
                              : "View only"}
                        </td>
                        <td className="sf-num sf-muted sf-hide-xs">
                          {formatTenantDisplayDateTime(grant.expiresAt)}
                        </td>
                        <td>
                          {canManageAccess && grant.isActive && (
                            <Button
                              variant="danger"
                              size="sm"
                              data-testid="revoke-link-btn"
                              onClick={() => void handleRevokeLink(grant.id)}
                            >
                              {locale === "vi" ? "Thu hồi link" : "Revoke Link"}
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Delivery & Download History */}
          <div style={{ marginTop: "1.35rem" }}>
            <SectionHeader
              title={locale === "vi" ? "Lịch sử giao & tải ảnh" : "Delivery & Download History"}
              count={albumDetail.recentEvents.length}
            />
            {albumDetail.recentEvents.length === 0 ? (
              <p className="sf-muted" style={{ fontSize: "var(--sf-text-xs)" }}>
                {locale === "vi" ? "Chưa có lịch sử truy cập hoặc tải ảnh." : "No delivery events yet."}
              </p>
            ) : (
              <div className="sf-table-wrap">
                <table className="sf-table">
                  <thead>
                    <tr>
                      <th>{locale === "vi" ? "Thời gian" : "Time"}</th>
                      <th>{locale === "vi" ? "Sự kiện" : "Event"}</th>
                      <th className="sf-hide-xs">{locale === "vi" ? "Tác nhân" : "Actor"}</th>
                      <th className="sf-hide-xs">{locale === "vi" ? "Chi tiết" : "Details"}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {albumDetail.recentEvents.map((ev) => (
                      <tr key={ev.id} data-testid={`delivery-event-${ev.eventType}`}>
                        <td className="sf-num sf-muted">
                          {formatTenantDisplayDateTime(ev.occurredAt)}
                        </td>
                        <td>
                          <strong>
                            {locale === "vi"
                              ? (DELIVERY_EVENT_LABELS[ev.eventType] ?? ev.eventType)
                              : ev.eventType}
                          </strong>
                        </td>
                        <td className="sf-muted sf-hide-xs">
                          {ev.actorType === "customer"
                            ? locale === "vi"
                              ? "Khách hàng"
                              : "Customer"
                            : locale === "vi"
                              ? "Nhân sự studio"
                              : "Staff"}
                        </td>
                        <td className="sf-muted sf-hide-xs">{ev.details ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </Card>
      )}
    </section>
  );
}
