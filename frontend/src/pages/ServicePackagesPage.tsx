import { useCallback, useEffect, useState, type FormEvent } from "react";
import type {
  ServicePackageCategory,
  ServicePackageDTO,
  ServicePackageItemInputDTO,
  ServicePackagePreviewDTO,
  StudioFlowClient,
} from "../api/client";

interface ServicePackagesPageProps {
  client: StudioFlowClient;
  permissions: string[];
}

export function ServicePackagesPage({ client, permissions }: ServicePackagesPageProps) {
  const canManage = permissions.includes("studio.package:manage");

  const [packages, setPackages] = useState<ServicePackageDTO[]>([]);
  const [preview, setPreview] = useState<ServicePackagePreviewDTO | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // B5: Edit Draft Package Version state
  const [editDraftTarget, setEditDraftTarget] = useState<{
    pkg: ServicePackageDTO;
    versionId: string;
    versionNumber: number;
  } | null>(null);
  const [editName, setEditName] = useState("");
  const [editCustomerDesc, setEditCustomerDesc] = useState("");
  const [editDurationMin, setEditDurationMin] = useState(120);
  const [editEditedCount, setEditEditedCount] = useState(2);
  const [editDeliveredCount, setEditDeliveredCount] = useState(2);
  const [editRefPriceVnd, setEditRefPriceVnd] = useState(4500000);

  // Create form state
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [category, setCategory] = useState<ServicePackageCategory>("bridal_portrait");
  const [customerDesc, setCustomerDesc] = useState("");
  const [durationMin, setDurationMin] = useState(120);
  const [sessionsCount, setSessionsCount] = useState(1);
  const [editedCount, setEditedCount] = useState(2);
  const [deliveredCount, setDeliveredCount] = useState(2);
  const [refPriceVnd, setRefPriceVnd] = useState(4500000);
  const [includesMakeup, setIncludesMakeup] = useState(true);
  const [includesCostume, setIncludesCostume] = useState(false);
  const [costumeAllowance, setCostumeAllowance] = useState(0);
  const [requireRoom, setRequireRoom] = useState(true);
  const [requirePhotographer, setRequirePhotographer] = useState(true);
  const [requireMakeupArtist, setRequireMakeupArtist] = useState(false);

  const loadPackages = useCallback(async () => {
    try {
      setError(null);
      const res = await client.listServicePackages({ limit: 50, offset: 0 });
      setPackages(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load service packages.");
    }
  }, [client]);

  useEffect(() => {
    void loadPackages();
  }, [loadPackages]);

  async function handleCreatePackage(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    const items: ServicePackageItemInputDTO[] = [];
    if (requireRoom) {
      items.push({
        itemType: "resource_requirement",
        resourceType: "studio_room",
        label: "Studio Room",
        quantity: 1,
        isRequired: true,
      });
    }
    if (requirePhotographer) {
      items.push({
        itemType: "resource_requirement",
        resourceType: "photographer",
        label: "Lead Photographer",
        quantity: 1,
        isRequired: true,
      });
    }
    if (requireMakeupArtist) {
      items.push({
        itemType: "resource_requirement",
        resourceType: "makeup_artist",
        label: "Makeup Artist",
        quantity: 1,
        isRequired: true,
      });
    }
    if (includesMakeup) {
      items.push({
        itemType: "makeup_service",
        label: "Bridal Makeup & Hair Styling",
        quantity: 1,
        isRequired: false,
      });
    }
    if (includesCostume && costumeAllowance > 0) {
      items.push({
        itemType: "costume_component",
        label: `DressRent Costume Entitlement (${costumeAllowance} gown(s))`,
        quantity: costumeAllowance,
        isRequired: false,
      });
    }

    try {
      const created = await client.createServicePackage({
        code,
        name,
        category,
        customerDescription: customerDesc || null,
        plannedDurationMinutes: durationMin,
        requiredSessionsCount: sessionsCount,
        includedEditedPhotosCount: editedCount,
        includedDeliveredPhotosCount: deliveredCount,
        includesMakeup,
        includesCostumeRental: includesCostume,
        costumeAllowanceCount: includesCostume ? costumeAllowance : 0,
        referencePriceVnd: refPriceVnd,
        items,
      });
      setCode("");
      setName("");
      setCustomerDesc("");
      setNotice(`Draft package ${created.code} created (v1). Publish to enable bookings.`);
      await loadPackages();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create service package.");
    }
  }

  async function handlePublish(pkg: ServicePackageDTO, versionId: string) {
    setError(null);
    setNotice(null);
    try {
      const updated = await client.publishServicePackageVersion(pkg.id, versionId);
      setNotice(`Package ${updated.code} published immutably and marked active.`);
      await loadPackages();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to publish package version.");
    }
  }

  async function handleNewDraft(pkg: ServicePackageDTO) {
    setError(null);
    setNotice(null);
    try {
      const ver = await client.createNextPackageDraft(pkg.id);
      setNotice(`Created editable draft v${ver.versionNumber} for ${pkg.code}.`);
      await loadPackages();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create new draft version.");
    }
  }

  async function handleArchive(pkg: ServicePackageDTO) {
    setError(null);
    setNotice(null);
    try {
      await client.archiveServicePackage(pkg.id);
      setNotice(`Package ${pkg.code} archived.`);
      await loadPackages();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to archive package.");
    }
  }

  async function handlePreview(pkg: ServicePackageDTO) {
    setError(null);
    try {
      const res = await client.previewServicePackage(pkg.id);
      setPreview(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load package preview.");
    }
  }

  function startEditPackageDraft(pkg: ServicePackageDTO) {
    const draftVer = pkg.versions.find((v) => v.status === "draft");
    if (!draftVer) return;
    setEditDraftTarget({ pkg, versionId: draftVer.id, versionNumber: draftVer.versionNumber });
    setEditName(draftVer.nameSnapshot);
    setEditCustomerDesc(pkg.customerDescription ?? "");
    setEditDurationMin(draftVer.plannedDurationMinutes);
    setEditEditedCount(draftVer.includedEditedPhotosCount);
    setEditDeliveredCount(draftVer.includedDeliveredPhotosCount);
    setEditRefPriceVnd(draftVer.referencePriceVnd);
  }

  async function handleSavePackageDraft(e: FormEvent) {
    e.preventDefault();
    if (!editDraftTarget) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await client.updateServicePackageDraft(
        editDraftTarget.pkg.id,
        editDraftTarget.versionId,
        {
          expectedVersion: editDraftTarget.pkg.version,
          name: editName.trim(),
          customerDescription: editCustomerDesc.trim() || null,
          plannedDurationMinutes: editDurationMin,
          includedEditedPhotosCount: editEditedCount,
          includedDeliveredPhotosCount: editDeliveredCount,
          referencePriceVnd: editRefPriceVnd,
        },
      );
      setEditDraftTarget(null);
      await loadPackages();
      setNotice(`Updated draft package ${updated.code} v${editDraftTarget.versionNumber}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update draft package.");
    }
  }

  return (
    <section className="sf-grid" data-testid="service-packages-page">
      {error && (
        <div className="sf-alert" data-testid="service-packages-error">
          {error}
        </div>
      )}
      {notice && (
        <div className="sf-card" data-testid="service-packages-notice">
          {notice}
        </div>
      )}

      {canManage && (
        <div className="sf-card">
          <h2>Create Studio Service Package (Draft)</h2>
          <p className="sf-subtitle">
            Packages are reusable templates. Reference prices in VND are informational only;
            costume components do not auto-reserve DressRent inventory.
          </p>
          <form className="sf-form" onSubmit={handleCreatePackage}>
            <div className="sf-row">
              <label>
                Package Code
                <input
                  data-testid="pkg-code-input"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="PKG-BRIDAL-01"
                  required
                />
              </label>
              <label>
                Package Name
                <input
                  data-testid="pkg-name-input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Signature Bridal Portrait"
                  required
                />
              </label>
              <label>
                Category
                <select
                  data-testid="pkg-category-select"
                  value={category}
                  onChange={(e) => setCategory(e.target.value as ServicePackageCategory)}
                >
                  <option value="bridal_portrait">Bridal Portrait</option>
                  <option value="wedding_studio">Wedding Studio</option>
                  <option value="pre_wedding">Pre-Wedding</option>
                  <option value="family">Family</option>
                  <option value="editorial">Editorial</option>
                  <option value="lookbook">Lookbook</option>
                  <option value="commercial">Commercial</option>
                  <option value="other">Other</option>
                </select>
              </label>
            </div>
            <div className="sf-row">
              <label>
                Duration (minutes)
                <input
                  data-testid="pkg-duration-input"
                  type="number"
                  min={15}
                  max={2880}
                  value={durationMin}
                  onChange={(e) => setDurationMin(Number(e.target.value))}
                  required
                />
              </label>
              <label>
                Sessions Count
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={sessionsCount}
                  onChange={(e) => setSessionsCount(Number(e.target.value))}
                  required
                />
              </label>
              <label>
                Edited Photos Target
                <input
                  data-testid="pkg-edited-input"
                  type="number"
                  min={0}
                  value={editedCount}
                  onChange={(e) => setEditedCount(Number(e.target.value))}
                  required
                />
              </label>
              <label>
                Delivered Photos Target
                <input
                  data-testid="pkg-delivered-input"
                  type="number"
                  min={0}
                  value={deliveredCount}
                  onChange={(e) => setDeliveredCount(Number(e.target.value))}
                  required
                />
              </label>
              <label>
                Reference Price (VND)
                <input
                  data-testid="pkg-price-input"
                  type="number"
                  min={0}
                  value={refPriceVnd}
                  onChange={(e) => setRefPriceVnd(Number(e.target.value))}
                  required
                />
              </label>
            </div>
            <label>
              Customer-Facing Description
              <input
                data-testid="pkg-customer-desc-input"
                value={customerDesc}
                onChange={(e) => setCustomerDesc(e.target.value)}
                placeholder="Includes studio loft session, retouched portraits, and online gallery"
              />
            </label>
            <div className="sf-row">
              <label>
                <input
                  type="checkbox"
                  checked={requireRoom}
                  onChange={(e) => setRequireRoom(e.target.checked)}
                />{" "}
                Require Studio Room
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={requirePhotographer}
                  onChange={(e) => setRequirePhotographer(e.target.checked)}
                />{" "}
                Require Photographer
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={requireMakeupArtist}
                  onChange={(e) => setRequireMakeupArtist(e.target.checked)}
                />{" "}
                Require Makeup Artist
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={includesMakeup}
                  onChange={(e) => setIncludesMakeup(e.target.checked)}
                />{" "}
                Includes Makeup Service
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={includesCostume}
                  onChange={(e) => {
                    setIncludesCostume(e.target.checked);
                    if (!e.target.checked) setCostumeAllowance(0);
                    else if (costumeAllowance === 0) setCostumeAllowance(1);
                  }}
                />{" "}
                Includes DressRent Costume Component
              </label>
              {includesCostume && (
                <label>
                  Costume Allowance
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={costumeAllowance}
                    onChange={(e) => setCostumeAllowance(Number(e.target.value))}
                  />
                </label>
              )}
            </div>
            <button type="submit" data-testid="create-pkg-btn">
              Create Draft Package
            </button>
          </form>
        </div>
      )}

      <div className="sf-card">
        <h3>Studio Service Packages &amp; Version History</h3>
        <div className="sf-table-wrap">
        <table className="sf-table" data-testid="service-packages-table">
          <thead>
            <tr>
              <th>Code</th>
              <th>Name</th>
              <th>Category</th>
              <th>Status</th>
              <th>Versions &amp; Targets</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {packages.map((pkg) => {
              const draftVer = pkg.versions.find((v) => v.status === "draft");
              return (
                <tr key={pkg.id} data-testid={`pkg-row-${pkg.code}`}>
                  <td>
                    <strong>{pkg.code}</strong>
                  </td>
                  <td>{pkg.name}</td>
                  <td>{pkg.category}</td>
                  <td>
                    <span className="sf-badge" data-testid={`pkg-status-${pkg.code}`}>
                      {pkg.status.toUpperCase()}
                    </span>
                  </td>
                  <td>
                    <ul>
                      {pkg.versions.map((v) => (
                        <li key={v.id}>
                          <strong>v{v.versionNumber}</strong> [{v.status}] —{" "}
                          {v.plannedDurationMinutes}m, {v.includedEditedPhotosCount} edited /{" "}
                          {v.includedDeliveredPhotosCount} delivered,{" "}
                          {v.referencePriceVnd.toLocaleString("en-US")} VND (ref)
                        </li>
                      ))}
                    </ul>
                  </td>
                  <td>
                    <button
                      type="button"
                      data-testid={`preview-pkg-${pkg.code}`}
                      onClick={() => void handlePreview(pkg)}
                    >
                      Preview
                    </button>
                    {canManage && draftVer && pkg.status !== "archived" && (
                      <>
                        <button
                          type="button"
                          data-testid={`edit-draft-pkg-${pkg.code}`}
                          onClick={() => startEditPackageDraft(pkg)}
                        >
                          Edit Draft
                        </button>
                        <button
                          type="button"
                          data-testid={`publish-pkg-${pkg.code}`}
                          onClick={() => void handlePublish(pkg, draftVer.id)}
                        >
                          Publish v{draftVer.versionNumber}
                        </button>
                      </>
                    )}
                    {canManage && !draftVer && pkg.status === "active" && (
                      <button
                        type="button"
                        data-testid={`new-draft-pkg-${pkg.code}`}
                        onClick={() => void handleNewDraft(pkg)}
                      >
                        New Draft Version
                      </button>
                    )}
                    {canManage && pkg.status !== "archived" && (
                      <button
                        type="button"
                        data-testid={`archive-pkg-${pkg.code}`}
                        onClick={() => void handleArchive(pkg)}
                      >
                        Archive
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
            {packages.length === 0 && (
              <tr>
                <td colSpan={6}>No studio service packages created yet.</td>
              </tr>
            )}
          </tbody>
        </table>
        </div>
      </div>

      {editDraftTarget && (
        <div className="sf-card" data-testid="edit-pkg-draft-panel">
          <h3>
            Edit Draft Package: {editDraftTarget.pkg.code} (v{editDraftTarget.versionNumber})
          </h3>
          <form className="sf-form" onSubmit={(e) => void handleSavePackageDraft(e)}>
            <div className="sf-row" style={{ gap: "0.75rem", flexWrap: "wrap" }}>
              <label>
                Package Name
                <input
                  data-testid="edit-pkg-name-input"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  required
                />
              </label>
              <label>
                Duration (minutes)
                <input
                  type="number"
                  min={15}
                  max={2880}
                  value={editDurationMin}
                  onChange={(e) => setEditDurationMin(Number(e.target.value))}
                  required
                />
              </label>
              <label>
                Edited Target
                <input
                  type="number"
                  min={0}
                  value={editEditedCount}
                  onChange={(e) => setEditEditedCount(Number(e.target.value))}
                  required
                />
              </label>
              <label>
                Delivered Target
                <input
                  type="number"
                  min={0}
                  value={editDeliveredCount}
                  onChange={(e) => setEditDeliveredCount(Number(e.target.value))}
                  required
                />
              </label>
              <label>
                Reference Price (VND)
                <input
                  type="number"
                  min={0}
                  data-testid="edit-pkg-price-input"
                  value={editRefPriceVnd}
                  onChange={(e) => setEditRefPriceVnd(Number(e.target.value))}
                  required
                />
              </label>
            </div>
            <label>
              Customer Description
              <input
                value={editCustomerDesc}
                onChange={(e) => setEditCustomerDesc(e.target.value)}
              />
            </label>
            <div className="sf-row" style={{ gap: "0.5rem" }}>
              <button type="submit" data-testid="save-pkg-draft-btn">
                Save Draft Changes
              </button>
              <button type="button" onClick={() => setEditDraftTarget(null)}>
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      {preview && (
        <div className="sf-card" data-testid="pkg-preview-panel">
          <h3>
            Package Preview: {preview.name} ({preview.packageCode} v{preview.versionNumber})
          </h3>
          <p>{preview.customerDescription || "No customer-facing description."}</p>
          <p>
            <strong>Duration:</strong> {preview.plannedDurationMinutes} min (
            {preview.requiredSessionsCount} session(s)) |{" "}
            <strong>Deliverables:</strong> {preview.includedEditedPhotosCount} edited /{" "}
            {preview.includedDeliveredPhotosCount} delivered photos
          </p>
          <p>
            <strong>Reference Price:</strong>{" "}
            {preview.referencePriceVnd.toLocaleString("en-US")} {preview.currency}
          </p>
          <p className="sf-subtitle">{preview.priceDisclaimer}</p>
          <p className="sf-subtitle">{preview.costumeReservationNotice}</p>
          <p>
            <strong>Required Resources:</strong>{" "}
            {preview.requiredResourceTypes.join(", ") || "None"}
          </p>
        </div>
      )}
    </section>
  );
}
