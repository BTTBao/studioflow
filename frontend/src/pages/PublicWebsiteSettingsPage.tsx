import { Suspense, lazy, useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import type {
  OwnerPortfolioAssetDTO,
  OwnerPublicCostumeListingDTO,
  OwnerPublicServiceListingDTO,
  OwnerPublicStudioProfileDTO,
  PublicStudioSiteDTO,
  ReferencePriceUnit,
  StudioFlowClient,
} from "../api/client";
import {
  AlertBanner,
  Button,
  Card,
  EmptyState,
  SectionHeader,
  SkeletonLines,
  StatusBadge,
} from "../components/ui/Primitives";
import type { PublicPageSection } from "./public/PublicStudioSite";

const LazyPublicStudioRenderer = lazy(() =>
  import("./public/PublicStudioSite").then((m) => ({ default: m.PublicStudioRenderer })),
);

interface PublicWebsiteSettingsPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

const PORTFOLIO_CATEGORIES = [
  { value: "wedding", label: "Ảnh cưới" },
  { value: "pre_wedding", label: "Pre-Wedding" },
  { value: "portrait", label: "Chân dung" },
  { value: "editorial", label: "Editorial" },
  { value: "lookbook", label: "Lookbook" },
  { value: "commercial", label: "Thương mại" },
  { value: "studio", label: "Không gian Studio" },
];

function formatVnd(amount: number): string {
  return `${new Intl.NumberFormat("vi-VN").format(amount)} ₫`;
}

export function PublicWebsiteSettingsPage({
  client,
  permissions,
}: PublicWebsiteSettingsPageProps) {
  const canManage = permissions.includes("public_site:manage");

  const [profile, setProfile] = useState<OwnerPublicStudioProfileDTO | null>(null);
  const [assets, setAssets] = useState<OwnerPortfolioAssetDTO[]>([]);
  const [services, setServices] = useState<OwnerPublicServiceListingDTO[]>([]);
  const [costumes, setCostumes] = useState<OwnerPublicCostumeListingDTO[]>([]);
  const [costumeDrafts, setCostumeDrafts] = useState<
    Record<
      string,
      {
        publicSlug: string;
        isPublished: boolean;
        showReferencePrice: boolean;
        referencePriceVnd: string;
        referencePriceUnit: ReferencePriceUnit;
        publicTitle: string;
        publicDescription: string;
        coverAssetId: string;
        displayOrder: number;
      }
    >
  >({});
  const [thumbBlobs, setThumbBlobs] = useState<Record<string, string>>({});
  const blobUrlsRef = useRef<string[]>([]);

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [copiedUrl, setCopiedUrl] = useState(false);

  // Editable draft form fields
  const [slug, setSlug] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [tagline, setTagline] = useState("");
  const [description, setDescription] = useState("");
  const [aboutStory, setAboutStory] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [businessAddress, setBusinessAddress] = useState("");
  const [openingHours, setOpeningHours] = useState("");
  const [heroAssetId, setHeroAssetId] = useState<string>("");
  const [socialInstagram, setSocialInstagram] = useState("");
  const [socialFacebook, setSocialFacebook] = useState("");
  const [socialTiktok, setSocialTiktok] = useState("");
  const [socialZalo, setSocialZalo] = useState("");
  const [socialMaps, setSocialMaps] = useState("");
  const [socialWebsite, setSocialWebsite] = useState("");
  const [customerPortalUrl, setCustomerPortalUrl] = useState("");

  // Portfolio upload form
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadCaption, setUploadCaption] = useState("");
  const [uploadCategory, setUploadCategory] = useState("wedding");
  const [uploadAlt, setUploadAlt] = useState("");
  const [uploadPublished, setUploadPublished] = useState(true);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Per-service draft form state
  const [svcDrafts, setSvcDrafts] = useState<
    Record<
      string,
      {
        publicSlug: string;
        isPublished: boolean;
        showReferencePrice: boolean;
        publicTitle: string;
        publicDescription: string;
        coverAssetId: string;
        displayOrder: number;
      }
    >
  >({});

  // Owner Draft Preview modal
  const [previewSite, setPreviewSite] = useState<PublicStudioSiteDTO | null>(null);
  const [previewSection, setPreviewSection] = useState<PublicPageSection>({ kind: "home" });
  const [previewBlobs, setPreviewBlobs] = useState<Record<string, string>>({});

  const revokeAllBlobs = useCallback(() => {
    for (const u of blobUrlsRef.current) {
      URL.revokeObjectURL(u);
    }
    blobUrlsRef.current = [];
  }, []);

  useEffect(() => {
    return () => revokeAllBlobs();
  }, [revokeAllBlobs]);

  const hydrateProfileForm = useCallback((p: OwnerPublicStudioProfileDTO) => {
    setSlug(p.slug);
    setDisplayName(p.draft.displayName);
    setTagline(p.draft.tagline ?? "");
    setDescription(p.draft.description ?? "");
    setAboutStory(p.draft.aboutStory ?? "");
    setContactPhone(p.draft.contactPhone ?? "");
    setContactEmail(p.draft.contactEmail ?? "");
    setBusinessAddress(p.draft.businessAddress ?? "");
    setOpeningHours(p.draft.openingHours ?? "");
    setHeroAssetId(p.draft.heroAssetId ?? "");
    setSocialInstagram(p.draft.socialLinks.instagram ?? "");
    setSocialFacebook(p.draft.socialLinks.facebook ?? "");
    setSocialTiktok(p.draft.socialLinks.tiktok ?? "");
    setSocialZalo(p.draft.socialLinks.zalo ?? "");
    setSocialMaps(p.draft.socialLinks.maps ?? "");
    setSocialWebsite(p.draft.socialLinks.website ?? "");
    setCustomerPortalUrl(p.draft.socialLinks.customerPortalUrl ?? "");
  }, []);

  const loadThumbnails = useCallback(
    async (items: OwnerPortfolioAssetDTO[]) => {
      const next: Record<string, string> = {};
      await Promise.all(
        items.map(async (item) => {
          try {
            const url = await client.fetchOwnerPortfolioImageBlobUrl(item.thumbnailUrl);
            blobUrlsRef.current.push(url);
            next[item.id] = url;
          } catch {
            // Skip failed preview load
          }
        }),
      );
      setThumbBlobs(next);
    },
    [client],
  );

  const loadAll = useCallback(async () => {
    if (!canManage) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [prof, assetList, svcList, costumeList] = await Promise.all([
        client.getPublicSiteProfile(),
        client.listPublicPortfolioAssets(),
        client.listOwnerPublicServices(),
        client.listOwnerPublicCostumes(),
      ]);
      setProfile(prof);
      hydrateProfileForm(prof);
      setAssets(assetList);
      setServices(svcList);
      setCostumes(costumeList);
      const nextSvcDrafts: typeof svcDrafts = {};
      for (const s of svcList) {
        nextSvcDrafts[s.packageId] = {
          publicSlug: s.publicSlug,
          isPublished: s.isPublished,
          showReferencePrice: s.showReferencePrice,
          publicTitle: s.publicTitle ?? "",
          publicDescription: s.publicDescription ?? "",
          coverAssetId: s.coverAssetId ?? "",
          displayOrder: s.displayOrder,
        };
      }
      setSvcDrafts(nextSvcDrafts);
      const nextCostumeDrafts: typeof costumeDrafts = {};
      for (const c of costumeList) {
        nextCostumeDrafts[c.productId] = {
          publicSlug:
            c.publicSlug ??
            c.productSku.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""),
          isPublished: c.isPublished,
          showReferencePrice: c.showReferencePrice,
          referencePriceVnd: c.referencePriceVnd !== null ? String(c.referencePriceVnd) : "",
          referencePriceUnit: c.referencePriceUnit,
          publicTitle: c.publicTitle ?? "",
          publicDescription: c.publicDescription ?? "",
          coverAssetId: c.coverAssetId ?? "",
          displayOrder: c.displayOrder,
        };
      }
      setCostumeDrafts(nextCostumeDrafts);
      void loadThumbnails(assetList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải cài đặt website studio.");
    } finally {
      setLoading(false);
    }
  }, [canManage, client, hydrateProfileForm, loadThumbnails]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSaveDraft(e: FormEvent) {
    e.preventDefault();
    setBusyAction("save-profile");
    setError(null);
    setNotice(null);
    try {
      const socialLinks: Record<string, string | null> = {};
      if (socialInstagram.trim()) socialLinks.instagram = socialInstagram.trim();
      if (socialFacebook.trim()) socialLinks.facebook = socialFacebook.trim();
      if (socialTiktok.trim()) socialLinks.tiktok = socialTiktok.trim();
      if (socialZalo.trim()) socialLinks.zalo = socialZalo.trim();
      if (socialMaps.trim()) socialLinks.maps = socialMaps.trim();
      if (socialWebsite.trim()) socialLinks.website = socialWebsite.trim();
      if (customerPortalUrl.trim()) socialLinks.customerPortalUrl = customerPortalUrl.trim();

      const updated = await client.updatePublicSiteProfile({
        slug: slug.trim().toLowerCase(),
        displayName: displayName.trim(),
        tagline: tagline.trim() || null,
        description: description.trim() || null,
        aboutStory: aboutStory.trim() || null,
        contactPhone: contactPhone.trim() || null,
        contactEmail: contactEmail.trim() || null,
        businessAddress: businessAddress.trim() || null,
        openingHours: openingHours.trim() || null,
        socialLinks,
        heroAssetId: heroAssetId || null,
      });
      setProfile(updated);
      hydrateProfileForm(updated);
      setNotice(
        "Đã lưu bản nháp website. Các thay đổi nháp chưa ảnh hưởng đến trang công khai cho đến khi bạn nhấn Xuất bản.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể lưu thông tin website.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handlePublish() {
    setBusyAction("publish");
    setError(null);
    setNotice(null);
    try {
      const updated = await client.publishPublicSite();
      setProfile(updated);
      setNotice(
        `Đã xuất bản website studio (phiên bản v${updated.publicationVersion}) tại ${updated.publicUrlPath}.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xuất bản website.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleUnpublish() {
    setBusyAction("unpublish");
    setError(null);
    setNotice(null);
    try {
      const updated = await client.unpublishPublicSite();
      setProfile(updated);
      setNotice("Đã tạm ẩn website công khai. Đường dẫn công khai sẽ trả về 404 cho khách truy cập.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tạm ẩn website.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleOpenPreview() {
    setBusyAction("preview");
    setError(null);
    try {
      const data = await client.getPublicSitePreview();
      const mediaUrls = new Set<string>();
      if (data.heroImageUrl) mediaUrls.add(data.heroImageUrl);
      for (const item of data.portfolio) {
        mediaUrls.add(item.imageUrl);
        mediaUrls.add(item.thumbnailUrl);
      }
      for (const svc of data.services) {
        if (svc.imageUrl) mediaUrls.add(svc.imageUrl);
      }
      const blobs: Record<string, string> = {};
      await Promise.all(
        Array.from(mediaUrls).map(async (u) => {
          try {
            const b = await client.fetchOwnerPortfolioImageBlobUrl(u);
            blobUrlsRef.current.push(b);
            blobs[u] = b;
          } catch {
            // Skip
          }
        }),
      );
      setPreviewBlobs(blobs);
      setPreviewSection({ kind: "home" });
      setPreviewSite(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể tải bản xem trước.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleUploadAsset(e: FormEvent) {
    e.preventDefault();
    if (!uploadFile) return;
    setBusyAction("upload-asset");
    setError(null);
    setNotice(null);
    try {
      const created = await client.uploadPublicPortfolioAsset(uploadFile, {
        title: uploadTitle.trim() || undefined,
        caption: uploadCaption.trim() || undefined,
        category: uploadCategory,
        altText: uploadAlt.trim() || uploadTitle.trim() || "Ảnh portfolio studio",
        isPublished: uploadPublished,
        displayOrder: assets.length,
      });
      setUploadTitle("");
      setUploadCaption("");
      setUploadAlt("");
      setUploadFile(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      const nextAssets = [...assets, created];
      setAssets(nextAssets);
      void loadThumbnails(nextAssets);
      setNotice("Đã tải ảnh portfolio công khai (đã tự động xóa dữ liệu EXIF/GPS).");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Tải ảnh portfolio thất bại.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleToggleAssetPublish(asset: OwnerPortfolioAssetDTO) {
    setBusyAction(`asset-${asset.id}`);
    setError(null);
    try {
      const updated = await client.updatePublicPortfolioAsset(asset.id, {
        isPublished: !asset.isPublished,
      });
      setAssets((prev) => prev.map((a) => (a.id === asset.id ? updated : a)));
      setNotice(
        updated.isPublished
          ? "Đã hiển thị ảnh trên bộ sưu tập công khai."
          : "Đã ẩn ảnh khỏi bộ sưu tập công khai.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật trạng thái ảnh.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDeleteAsset(asset: OwnerPortfolioAssetDTO) {
    setBusyAction(`del-asset-${asset.id}`);
    setError(null);
    try {
      await client.deletePublicPortfolioAsset(asset.id);
      setAssets((prev) => prev.filter((a) => a.id !== asset.id));
      if (heroAssetId === asset.id) setHeroAssetId("");
      setNotice("Đã xóa ảnh khỏi thư viện portfolio công khai.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xóa ảnh.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSaveServiceListing(pkgId: string) {
    const draft = svcDrafts[pkgId];
    if (!draft) return;
    setBusyAction(`svc-${pkgId}`);
    setError(null);
    setNotice(null);
    try {
      const updated = await client.upsertOwnerPublicService(pkgId, {
        publicSlug: draft.publicSlug.trim().toLowerCase() || undefined,
        isPublished: draft.isPublished,
        showReferencePrice: draft.showReferencePrice,
        publicTitle: draft.publicTitle.trim() || null,
        publicDescription: draft.publicDescription.trim() || null,
        coverAssetId: draft.coverAssetId || null,
        displayOrder: draft.displayOrder,
      });
      setServices((prev) => prev.map((s) => (s.packageId === pkgId ? updated : s)));
      setNotice(`Đã cập nhật hiển thị website cho gói "${updated.packageName}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật gói chụp công khai.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleSaveCostumeListing(productId: string) {
    const d = costumeDrafts[productId];
    if (!d) return;
    setBusyAction(`save-costume-${productId}`);
    setError(null);
    setNotice(null);
    try {
      const parsedPrice =
        d.referencePriceVnd.trim() === "" ? null : Number(d.referencePriceVnd.trim());
      if (parsedPrice !== null && (!Number.isInteger(parsedPrice) || parsedPrice < 0)) {
        throw new Error("Giá thuê tham khảo phải là số nguyên không âm (VND).");
      }
      const updated = await client.upsertOwnerPublicCostume(productId, {
        publicSlug: d.publicSlug.trim().toLowerCase(),
        isPublished: d.isPublished,
        showReferencePrice: d.showReferencePrice,
        referencePriceVnd: parsedPrice,
        referencePriceUnit: d.referencePriceUnit,
        publicTitle: d.publicTitle.trim() || null,
        publicDescription: d.publicDescription.trim() || null,
        coverAssetId: d.coverAssetId || null,
        displayOrder: d.displayOrder,
      });
      setCostumes((prev) => prev.map((c) => (c.productId === productId ? updated : c)));
      setNotice(`Đã cập nhật hiển thị trang phục "${updated.productName}" trên website công khai.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể cập nhật hiển thị trang phục.");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleCopyUrl() {
    if (!profile) return;
    const fullUrl = `${window.location.origin}${profile.publicUrlPath}`;
    try {
      await navigator.clipboard.writeText(fullUrl);
      setCopiedUrl(true);
      window.setTimeout(() => setCopiedUrl(false), 2500);
    } catch {
      setNotice(`Đường dẫn công khai: ${fullUrl}`);
    }
  }

  if (!canManage) {
    return (
      <section className="sf-stack" data-testid="website-settings-denied">
        <AlertBanner
          tone="warning"
          message="Chỉ Chủ studio (Owner) mới có quyền cấu hình và xuất bản Website công khai."
        />
      </section>
    );
  }

  const fullPublicUrl = profile ? `${window.location.origin}${profile.publicUrlPath}` : "";

  return (
    <section className="sf-stack" data-testid="public-website-settings-page">
      <Card>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            flexWrap: "wrap",
            gap: "1rem",
          }}
        >
          <div>
            <SectionHeader
              title="Website công khai của Studio"
              subtitle="Xuất bản trang giới thiệu, bộ sưu tập ảnh được ủy quyền và các gói chụp cho khách hàng mà không cần viết mã."
            />
            {profile && (
              <div
                style={{
                  display: "flex",
                  flexWrap: "wrap",
                  alignItems: "center",
                  gap: "0.6rem",
                  marginTop: "0.65rem",
                }}
              >
                <StatusBadge
                  tone={
                    profile.status === "published"
                      ? "success"
                      : profile.status === "unpublished"
                        ? "warning"
                        : "neutral"
                  }
                  data-testid="website-status-badge"
                >
                  {profile.status === "published"
                    ? `Đang công khai (v${profile.publicationVersion})`
                    : profile.status === "unpublished"
                      ? "Đã tạm ẩn"
                      : "Bản nháp"}
                </StatusBadge>
                {profile.hasUnpublishedChanges && (
                  <StatusBadge
                    tone="info"
                    data-testid="website-unpublished-changes-badge"
                  >
                    Có thay đổi nháp chưa xuất bản
                  </StatusBadge>
                )}
                <code
                  data-testid="website-public-url-display"
                  style={{
                    fontSize: "0.84rem",
                    padding: "0.2rem 0.55rem",
                    background: "var(--sf-bg-subtle, #f1f5f9)",
                    borderRadius: "6px",
                  }}
                >
                  {fullPublicUrl}
                </code>
              </div>
            )}
          </div>

          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
            <Button
              variant="secondary"
              size="sm"
              data-testid="website-copy-url-btn"
              onClick={() => void handleCopyUrl()}
              disabled={!profile}
            >
              {copiedUrl ? "Đã sao chép URL" : "Sao chép đường dẫn"}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              data-testid="website-preview-btn"
              onClick={() => void handleOpenPreview()}
              disabled={busyAction !== null}
            >
              {busyAction === "preview" ? "Đang tải xem trước…" : "Xem trước bản nháp"}
            </Button>
            {profile?.status === "published" && (
              <a
                href={profile.publicUrlPath}
                target="_blank"
                rel="noopener noreferrer"
                className="sf-btn sf-btn-secondary sf-btn-sm"
                data-testid="website-open-live-link"
              >
                Mở trang công khai
              </a>
            )}
            <Button
              variant="primary"
              size="sm"
              data-testid="website-publish-btn"
              onClick={() => void handlePublish()}
              disabled={busyAction !== null || !profile?.configured}
            >
              {busyAction === "publish" ? "Đang xuất bản…" : "Xuất bản website"}
            </Button>
            {profile?.status === "published" && (
              <Button
                variant="danger"
                size="sm"
                data-testid="website-unpublish-btn"
                onClick={() => void handleUnpublish()}
                disabled={busyAction !== null}
              >
                Tạm ẩn
              </Button>
            )}
          </div>
        </div>
      </Card>

      {error && <AlertBanner tone="danger" message={error} testId="website-settings-error" />}
      {notice && <AlertBanner tone="success" message={notice} testId="website-settings-notice" />}

      {loading ? (
        <Card>
          <SkeletonLines rows={5} />
        </Card>
      ) : (
        <>
          {/* 1. Studio Profile Draft Editor */}
          <Card>
            <SectionHeader
              title="1. Thông tin Studio & Đường dẫn (Bản nháp)"
              subtitle="Màu sắc thương hiệu và logo được kế thừa tự động từ mục Thương hiệu (Branding). Lưu nháp sẽ không làm thay đổi trang đang chạy."
            />
            <form className="sf-form-grid" onSubmit={(e) => void handleSaveDraft(e)}>
              <label>
                <span>
                  Đường dẫn website (slug) <span className="sf-req">*</span>
                </span>
                <input
                  type="text"
                  data-testid="website-slug-input"
                  value={slug}
                  onChange={(e) => setSlug(e.target.value)}
                  placeholder="vd: maison-lua-wedding"
                  required
                />
              </label>

              <label>
                <span>
                  Tên hiển thị công khai <span className="sf-req">*</span>
                </span>
                <input
                  type="text"
                  data-testid="website-display-name-input"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  required
                />
              </label>

              <label className="sf-form-span-2">
                <span>Khẩu hiệu (Tagline)</span>
                <input
                  type="text"
                  data-testid="website-tagline-input"
                  value={tagline}
                  onChange={(e) => setTagline(e.target.value)}
                  placeholder="VD: Nghệ thuật ảnh cưới ánh sáng tự nhiên tại Sài Gòn"
                />
              </label>

              <label className="sf-form-span-2">
                <span>Giới thiệu ngắn (Hero)</span>
                <textarea
                  rows={2}
                  data-testid="website-description-input"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </label>

              <label className="sf-form-span-2">
                <span>Câu chuyện Studio (Trang Giới thiệu)</span>
                <textarea
                  rows={4}
                  data-testid="website-about-story-input"
                  value={aboutStory}
                  onChange={(e) => setAboutStory(e.target.value)}
                />
              </label>

              <label>
                <span>Số điện thoại công khai</span>
                <input
                  type="tel"
                  data-testid="website-phone-input"
                  value={contactPhone}
                  onChange={(e) => setContactPhone(e.target.value)}
                  placeholder="0901 234 567"
                />
              </label>

              <label>
                <span>Email công khai</span>
                <input
                  type="email"
                  data-testid="website-email-input"
                  value={contactEmail}
                  onChange={(e) => setContactEmail(e.target.value)}
                  placeholder="hello@studio.vn"
                />
              </label>

              <label>
                <span>Địa chỉ Studio</span>
                <input
                  type="text"
                  data-testid="website-address-input"
                  value={businessAddress}
                  onChange={(e) => setBusinessAddress(e.target.value)}
                />
              </label>

              <label>
                <span>Giờ mở cửa</span>
                <input
                  type="text"
                  data-testid="website-hours-input"
                  value={openingHours}
                  onChange={(e) => setOpeningHours(e.target.value)}
                  placeholder="09:00 - 20:00 (Thứ 2 - Chủ nhật)"
                />
              </label>

              <label>
                <span>Ảnh bìa chính (Hero)</span>
                <select
                  data-testid="website-hero-select"
                  value={heroAssetId}
                  onChange={(e) => setHeroAssetId(e.target.value)}
                >
                  <option value="">Tự động chọn ảnh portfolio đầu tiên</option>
                  {assets.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.title || a.altText} ({a.isPublished ? "Công khai" : "Đang ẩn"})
                    </option>
                  ))}
                </select>
              </label>

              <label>
                <span>Instagram (https://)</span>
                <input
                  type="url"
                  value={socialInstagram}
                  onChange={(e) => setSocialInstagram(e.target.value)}
                  placeholder="https://instagram.com/..."
                />
              </label>

              <label>
                <span>Facebook (https://)</span>
                <input
                  type="url"
                  value={socialFacebook}
                  onChange={(e) => setSocialFacebook(e.target.value)}
                  placeholder="https://facebook.com/..."
                />
              </label>

              <label>
                <span>TikTok / Zalo (https://)</span>
                <input
                  type="url"
                  value={socialZalo}
                  onChange={(e) => setSocialZalo(e.target.value)}
                  placeholder="https://zalo.me/..."
                />
              </label>

              <label>
                <span>Google Maps (https://)</span>
                <input
                  type="url"
                  value={socialMaps}
                  onChange={(e) => setSocialMaps(e.target.value)}
                  placeholder="https://maps.google.com/..."
                />
              </label>

              <label>
                <span>Liên kết Cổng nhận ảnh khách hàng (tùy chọn)</span>
                <input
                  type="text"
                  value={customerPortalUrl}
                  onChange={(e) => setCustomerPortalUrl(e.target.value)}
                  placeholder="/portal/albums/... hoặc https://..."
                />
              </label>

              <div className="sf-form-span-2" style={{ display: "flex", gap: "0.75rem" }}>
                <Button
                  type="submit"
                  variant="primary"
                  data-testid="website-save-draft-btn"
                  disabled={busyAction !== null}
                >
                  {busyAction === "save-profile" ? "Đang lưu…" : "Lưu bản nháp"}
                </Button>
              </div>
            </form>
          </Card>

          {/* 2. Public Portfolio Library */}
          <Card>
            <SectionHeader
              title="2. Bộ sưu tập ảnh công khai (Portfolio)"
              subtitle="Chỉ ảnh được Chủ studio tải lên trực tiếp tại đây mới có thể hiển thị công khai. Ảnh trong Album giao khách riêng tư tuyệt đối không tự động công khai. Dữ liệu EXIF/GPS được tự động gỡ bỏ."
            />

            <form
              className="sf-form-grid"
              style={{ marginBottom: "1.25rem" }}
              onSubmit={(e) => void handleUploadAsset(e)}
            >
              <label>
                <span>
                  Chọn tệp ảnh (JPEG/PNG/WebP, tối đa 10MB) <span className="sf-req">*</span>
                </span>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  data-testid="website-portfolio-file-input"
                  onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                  required
                />
              </label>

              <label>
                <span>Tiêu đề ảnh</span>
                <input
                  type="text"
                  data-testid="website-portfolio-title-input"
                  value={uploadTitle}
                  onChange={(e) => setUploadTitle(e.target.value)}
                  placeholder="VD: Ánh sáng buổi sáng tại Studio"
                />
              </label>

              <label>
                <span>Chủ đề</span>
                <select
                  data-testid="website-portfolio-category-select"
                  value={uploadCategory}
                  onChange={(e) => setUploadCategory(e.target.value)}
                >
                  {PORTFOLIO_CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </label>

              <label>
                <span>Mô tả thay thế (Alt text cho truy cập)</span>
                <input
                  type="text"
                  data-testid="website-portfolio-alt-input"
                  value={uploadAlt}
                  onChange={(e) => setUploadAlt(e.target.value)}
                  placeholder="VD: Cô dâu bên khung cửa ánh nắng tự nhiên"
                />
              </label>

              <label className="sf-form-span-2">
                <span>Chú thích ảnh</span>
                <input
                  type="text"
                  value={uploadCaption}
                  onChange={(e) => setUploadCaption(e.target.value)}
                  placeholder="Mô tả ngắn gọn phong cách chụp hoặc bối cảnh"
                />
              </label>

              <div
                className="sf-form-span-2"
                style={{ display: "flex", alignItems: "center", gap: "1rem", flexWrap: "wrap" }}
              >
                <label style={{ flexDirection: "row", alignItems: "center", gap: "0.45rem" }}>
                  <input
                    type="checkbox"
                    checked={uploadPublished}
                    onChange={(e) => setUploadPublished(e.target.checked)}
                  />
                  <span>Cho phép hiển thị công khai ngay khi tải lên</span>
                </label>
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  data-testid="website-portfolio-upload-btn"
                  disabled={!uploadFile || busyAction !== null}
                >
                  {busyAction === "upload-asset" ? "Đang tải lên…" : "Tải ảnh Portfolio"}
                </Button>
              </div>
            </form>

            {assets.length === 0 ? (
              <EmptyState
                title="Chưa có ảnh portfolio nào"
                description="Tải lên những bức ảnh tiêu biểu đã được cấp phép công khai để hoàn thiện website studio."
              />
            ) : (
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
                  gap: "1rem",
                }}
              >
                {assets.map((asset) => (
                  <div
                    key={asset.id}
                    data-testid={`owner-portfolio-card-${asset.id}`}
                    style={{
                      border: "1px solid var(--sf-border, #e2e8f0)",
                      borderRadius: "10px",
                      overflow: "hidden",
                      background: "#fff",
                      display: "flex",
                      flexDirection: "column",
                    }}
                  >
                    <div
                      style={{
                        aspectRatio: "4 / 3",
                        background: "#f1f5f9",
                        overflow: "hidden",
                      }}
                    >
                      {thumbBlobs[asset.id] && (
                        <img
                          src={thumbBlobs[asset.id]}
                          alt={asset.altText}
                          style={{ width: "100%", height: "100%", objectFit: "cover" }}
                        />
                      )}
                    </div>
                    <div style={{ padding: "0.75rem", display: "flex", flexDirection: "column", gap: "0.45rem" }}>
                      <div style={{ display: "flex", justifyContent: "space-between", gap: "0.4rem", alignItems: "center" }}>
                        <strong style={{ fontSize: "0.88rem" }}>
                          {asset.title || "Chưa đặt tiêu đề"}
                        </strong>
                        <StatusBadge tone={asset.isPublished ? "success" : "neutral"}>
                          {asset.isPublished ? "Công khai" : "Đang ẩn"}
                        </StatusBadge>
                      </div>
                      <span style={{ fontSize: "0.76rem", color: "#64748b" }}>
                        {asset.width}×{asset.height}px
                        {heroAssetId === asset.id ? " · Ảnh bìa Hero" : ""}
                      </span>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem", marginTop: "0.25rem" }}>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setHeroAssetId(asset.id)}
                          disabled={heroAssetId === asset.id}
                        >
                          {heroAssetId === asset.id ? "Đang là Hero" : "Đặt làm Hero"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          data-testid={`owner-portfolio-toggle-${asset.id}`}
                          onClick={() => void handleToggleAssetPublish(asset)}
                          disabled={busyAction !== null}
                        >
                          {asset.isPublished ? "Ẩn ảnh" : "Công khai"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => void handleDeleteAsset(asset)}
                          disabled={busyAction !== null}
                        >
                          Xóa
                        </Button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          {/* 3. Public Service Packages Controls */}
          <Card>
            <SectionHeader
              title="3. Gói dịch vụ hiển thị trên Website"
              subtitle="Chỉ các gói chụp đã xuất bản phiên bản (Published) mới có thể bật công khai. Dữ liệu nội bộ, ghi chú chi phí và phân công phòng/nhân sự tuyệt đối không hiển thị."
            />
            {services.length === 0 ? (
              <EmptyState
                title="Chưa có gói dịch vụ nào"
                description="Tạo và xuất bản gói chụp trong mục Gói chụp trước khi đưa lên website."
              />
            ) : (
              <div className="sf-stack" style={{ gap: "0.85rem" }}>
                {services.map((svc) => {
                  const d = svcDrafts[svc.packageId];
                  if (!d) return null;
                  return (
                    <div
                      key={svc.packageId}
                      data-testid={`owner-public-service-${svc.packageCode}`}
                      style={{
                        border: "1px solid var(--sf-border, #e2e8f0)",
                        borderRadius: "10px",
                        padding: "1rem",
                        background: "#fff",
                        display: "flex",
                        flexDirection: "column",
                        gap: "0.75rem",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                        <div>
                          <strong>{svc.packageName}</strong>{" "}
                          <span style={{ color: "#64748b", fontSize: "0.84rem" }}>
                            ({svc.packageCode})
                          </span>
                          {svc.referencePriceVnd !== null && (
                            <div style={{ fontSize: "0.82rem", color: "#475569", marginTop: "0.15rem" }}>
                              Giá tham khảo: {formatVnd(svc.referencePriceVnd)} ·{" "}
                              {svc.estimatedDurationMinutes} phút
                            </div>
                          )}
                        </div>
                        <StatusBadge tone={svc.canPublishToWebsite ? "success" : "warning"}>
                          {svc.canPublishToWebsite
                            ? `Phiên bản v${svc.publishedVersionNumber} sẵn sàng`
                            : "Cần xuất bản gói trước"}
                        </StatusBadge>
                      </div>

                      <div className="sf-form-grid">
                        <label>
                          <span>Đường dẫn gói (slug)</span>
                          <input
                            type="text"
                            value={d.publicSlug}
                            onChange={(e) =>
                              setSvcDrafts((prev) => ({
                                ...prev,
                                [svc.packageId]: { ...d, publicSlug: e.target.value },
                              }))
                            }
                          />
                        </label>
                        <label>
                          <span>Ảnh đại diện gói (từ Portfolio)</span>
                          <select
                            value={d.coverAssetId}
                            onChange={(e) =>
                              setSvcDrafts((prev) => ({
                                ...prev,
                                [svc.packageId]: { ...d, coverAssetId: e.target.value },
                              }))
                            }
                          >
                            <option value="">Không chọn ảnh riêng</option>
                            {assets.map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.title || a.altText} ({a.isPublished ? "Công khai" : "Đang ẩn"})
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>

                      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "1.25rem" }}>
                        <label style={{ flexDirection: "row", alignItems: "center", gap: "0.45rem" }}>
                          <input
                            type="checkbox"
                            data-testid={`owner-svc-publish-${svc.packageCode}`}
                            disabled={!svc.canPublishToWebsite}
                            checked={d.isPublished}
                            onChange={(e) =>
                              setSvcDrafts((prev) => ({
                                ...prev,
                                [svc.packageId]: { ...d, isPublished: e.target.checked },
                              }))
                            }
                          />
                          <span>Hiển thị gói này trên Website công khai</span>
                        </label>
                        <label style={{ flexDirection: "row", alignItems: "center", gap: "0.45rem" }}>
                          <input
                            type="checkbox"
                            data-testid={`owner-svc-price-${svc.packageCode}`}
                            disabled={!svc.canPublishToWebsite}
                            checked={d.showReferencePrice}
                            onChange={(e) =>
                              setSvcDrafts((prev) => ({
                                ...prev,
                                [svc.packageId]: { ...d, showReferencePrice: e.target.checked },
                              }))
                            }
                          />
                          <span>Hiển thị giá tham khảo (VND)</span>
                        </label>
                        <Button
                          variant="secondary"
                          size="sm"
                          data-testid={`owner-svc-save-${svc.packageCode}`}
                          onClick={() => void handleSaveServiceListing(svc.packageId)}
                          disabled={busyAction !== null || !svc.canPublishToWebsite}
                        >
                          Lưu hiển thị gói
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>

          {/* 4. Public DressRent Costume Catalog Controls */}
          <Card>
            <SectionHeader
              title="4. Trang phục cho thuê hiển thị trên Website (DressRent)"
              subtitle="Mục Trang phục chỉ xuất hiện trên menu website công khai khi bạn bật ít nhất một mẫu trang phục. Số seri vật lý, trạng thái kho, lịch bảo trì và đơn thuê của khách khác tuyệt đối không được công khai."
            />
            {costumes.length === 0 ? (
              <EmptyState
                title="Chưa có mẫu trang phục nào trong danh mục"
                description="Tạo sản phẩm và size trong mục Danh mục & Tài sản (DressRent) nếu studio cung cấp dịch vụ cho thuê trang phục."
              />
            ) : (
              <div className="sf-stack" style={{ gap: "0.85rem" }}>
                {costumes.map((item) => {
                  const d = costumeDrafts[item.productId];
                  if (!d) return null;
                  return (
                    <div
                      key={item.productId}
                      data-testid={`owner-public-costume-${item.productSku}`}
                      style={{
                        border: "1px solid var(--sf-border, #e2e8f0)",
                        borderRadius: "10px",
                        padding: "1rem",
                        background: "#fff",
                        display: "flex",
                        flexDirection: "column",
                        gap: "0.75rem",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                        <div>
                          <strong>{item.productName}</strong>{" "}
                          <span style={{ color: "#64748b", fontSize: "0.84rem" }}>
                            ({item.productSku})
                            {item.categoryName ? ` · ${item.categoryName}` : ""}
                          </span>
                          {item.availableSizes.length > 0 && (
                            <div style={{ fontSize: "0.82rem", color: "#475569", marginTop: "0.15rem" }}>
                              Các size: {Array.from(new Set(item.availableSizes.map((s) => s.sizeLabel))).join(", ")}
                            </div>
                          )}
                        </div>
                        <StatusBadge tone={item.isPublished ? "success" : "neutral"}>
                          {item.isPublished ? "Đang công khai" : "Đang ẩn"}
                        </StatusBadge>
                      </div>

                      <div className="sf-form-grid">
                        <label>
                          <span>Đường dẫn trang phục (slug)</span>
                          <input
                            type="text"
                            value={d.publicSlug}
                            onChange={(e) =>
                              setCostumeDrafts((prev) => ({
                                ...prev,
                                [item.productId]: { ...d, publicSlug: e.target.value },
                              }))
                            }
                          />
                        </label>
                        <label>
                          <span>Ảnh đại diện (từ Portfolio đã công khai)</span>
                          <select
                            data-testid={`owner-costume-cover-${item.productSku}`}
                            value={d.coverAssetId}
                            onChange={(e) =>
                              setCostumeDrafts((prev) => ({
                                ...prev,
                                [item.productId]: { ...d, coverAssetId: e.target.value },
                              }))
                            }
                          >
                            <option value="">Không chọn ảnh riêng</option>
                            {assets.map((a) => (
                              <option key={a.id} value={a.id}>
                                {a.title || a.altText} ({a.isPublished ? "Công khai" : "Đang ẩn"})
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          <span>Giá thuê tham khảo (VND)</span>
                          <input
                            type="number"
                            min={0}
                            step={50000}
                            data-testid={`owner-costume-price-input-${item.productSku}`}
                            value={d.referencePriceVnd}
                            placeholder="VD: 1500000"
                            onChange={(e) =>
                              setCostumeDrafts((prev) => ({
                                ...prev,
                                [item.productId]: { ...d, referencePriceVnd: e.target.value },
                              }))
                            }
                          />
                        </label>
                        <label>
                          <span>Đơn vị giá tham khảo</span>
                          <select
                            value={d.referencePriceUnit}
                            onChange={(e) =>
                              setCostumeDrafts((prev) => ({
                                ...prev,
                                [item.productId]: {
                                  ...d,
                                  referencePriceUnit: e.target.value as ReferencePriceUnit,
                                },
                              }))
                            }
                          >
                            <option value="per_day">/ ngày</option>
                            <option value="per_session">/ buổi chụp</option>
                            <option value="per_event">/ sự kiện</option>
                          </select>
                        </label>
                      </div>

                      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: "1.25rem" }}>
                        <label style={{ flexDirection: "row", alignItems: "center", gap: "0.45rem" }}>
                          <input
                            type="checkbox"
                            data-testid={`owner-costume-publish-${item.productSku}`}
                            checked={d.isPublished}
                            onChange={(e) =>
                              setCostumeDrafts((prev) => ({
                                ...prev,
                                [item.productId]: { ...d, isPublished: e.target.checked },
                              }))
                            }
                          />
                          <span>Hiển thị mẫu trang phục này trên Website công khai</span>
                        </label>
                        <label style={{ flexDirection: "row", alignItems: "center", gap: "0.45rem" }}>
                          <input
                            type="checkbox"
                            data-testid={`owner-costume-show-price-${item.productSku}`}
                            checked={d.showReferencePrice}
                            onChange={(e) =>
                              setCostumeDrafts((prev) => ({
                                ...prev,
                                [item.productId]: { ...d, showReferencePrice: e.target.checked },
                              }))
                            }
                          />
                          <span>Hiển thị giá thuê tham khảo (VND)</span>
                        </label>
                        <Button
                          variant="secondary"
                          size="sm"
                          data-testid={`owner-costume-save-${item.productSku}`}
                          onClick={() => void handleSaveCostumeListing(item.productId)}
                          disabled={busyAction !== null}
                        >
                          Lưu hiển thị trang phục
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Card>
        </>
      )}

      {/* Full-Screen Owner Draft Preview Overlay (noindex) */}
      {previewSite && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Xem trước bản nháp website studio"
          data-testid="website-preview-modal"
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 1200,
            background: "#fff",
            overflowY: "auto",
          }}
        >
          <Suspense fallback={<div style={{ padding: "3rem", textAlign: "center" }}>Đang tải bản xem trước…</div>}>
            <LazyPublicStudioRenderer
              site={previewSite}
              section={previewSection}
              onNavigate={setPreviewSection}
              previewBlobUrls={previewBlobs}
              onClosePreview={() => setPreviewSite(null)}
            />
          </Suspense>
        </div>
      )}
    </section>
  );
}
