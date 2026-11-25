import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMarketplace } from "../features/marketplace/MarketplaceContext";
import { orderService } from "../services/orderService";
import { productService } from "../services/productService";
import { authService } from "../services/authService";
import type { Order, OrderItem, Product } from "../types/marketplace";
import { EmptyState, ErrorMessage, Loading } from "../components/Feedback";

interface TrackingStep {
  key: string;
  label: string;
  labelTh: string;
  descriptionTh: string;
  locationTh: string;
  icon: string;
  offsetMinutes: number;
}

const TRACKING_STEPS: TrackingStep[] = [
  {
    key: "PAID",
    label: "Payment Confirmed",
    labelTh: "ชำระเงินสำเร็จ",
    descriptionTh: "คำสั่งซื้อและการชำระเงินได้รับการยืนยันจากระบบเรียบร้อยแล้ว รายการเข้าสู่คิวจัดเตรียมของ Atelier",
    locationTh: "Clothify Payment Hub (Online)",
    icon: "💳",
    offsetMinutes: 0,
  },
  {
    key: "PREPARING",
    label: "Preparing in Atelier",
    labelTh: "Atelier กำลังเตรียมสินค้า",
    descriptionTh: "ร้านค้าได้รับคำสั่งซื้อแล้ว กำลังดำเนินการตรวจสอบคุณภาพ (QC) และบรรจุลงกล่องพัสดุอย่างประณีต",
    locationTh: "Boutique Atelier Studio, Bangkok",
    icon: "📦",
    offsetMinutes: 45,
  },
  {
    key: "DISPATCHED",
    label: "Handed to Courier",
    labelTh: "ส่งมอบให้บริษัทขนส่ง",
    descriptionTh: "เจ้าหน้าที่บริษัทขนส่งเข้ารับพัสดุจากร้านค้า และบันทึกรหัสพัสดุเข้าระบบเรียบร้อยแล้ว",
    locationTh: "จุดรับพัสดุ Kerry Express Partner, กรุงเทพฯ",
    icon: "🚚",
    offsetMinutes: 180,
  },
  {
    key: "IN_TRANSIT",
    label: "In Transit / Sorting Hub",
    labelTh: "พัสดุถึงศูนย์กระจายสินค้า",
    descriptionTh: "พัสดุเดินทางถึงศูนย์คัดแยกหลัก และกำลังดำเนินการส่งต่อไปยังศูนย์กระจายสินค้าปลายทางในพื้นที่ของคุณ",
    locationTh: "ศูนย์คัดแยกหลัก BKK Central Distribution Hub",
    icon: "🏢",
    offsetMinutes: 480,
  },
  {
    key: "OUT_FOR_DELIVERY",
    label: "Out for Delivery",
    labelTh: "พนักงานกำลังนำจ่ายพัสดุ",
    descriptionTh: "พนักงานส่งพัสดุกำลังเดินทางนำพัสดุไปส่งยังที่อยู่ของคุณ โปรดเตรียมรับโทรศัพท์จากพนักงานนำส่ง",
    locationTh: "สายส่งพื้นที่ปลายทาง (พนักงานนำส่งกำลังเดินทาง)",
    icon: "🛵",
    offsetMinutes: 720,
  },
  {
    key: "DELIVERED",
    label: "Delivered",
    labelTh: "จัดส่งพัสดุสำเร็จ",
    descriptionTh: "พัสดุได้รับการจัดส่งถึงที่หมายเรียบร้อยแล้ว มีผู้ลงชื่อรับสินค้าสมบูรณ์",
    locationTh: "ที่อยู่จัดส่งของผู้รับ (ลงชื่อรับสินค้าเรียบร้อย)",
    icon: "✨",
    offsetMinutes: 765,
  },
];

function money(val: number): string {
  return `$${val.toFixed(2)}`;
}

function formatShortOrderId(orderId: string): string {
  if (!orderId) return "";
  const clean = orderId.replace(/-/g, "").toUpperCase();
  return `#${clean.slice(0, 8)}`;
}

function computeStepTimestamp(baseIsoString: string, offsetMinutes: number): string {
  try {
    const base = new Date(baseIsoString);
    if (isNaN(base.getTime())) return new Date().toLocaleString("th-TH");
    const target = new Date(base.getTime() + offsetMinutes * 60 * 1000);
    return target.toLocaleString("th-TH", {
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return new Date().toLocaleString("th-TH");
  }
}

export function OrderTrackingPage() {
  const { orderId = "" } = useParams();
  const { user } = useMarketplace();

  const [order, setOrder] = useState<Order | null>(null);
  const [productsMap, setProductsMap] = useState<Record<string, Product>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  // Simulation state: index 0 to 5
  const [simStep, setSimStep] = useState<number>(() => {
    try {
      const saved = localStorage.getItem(`order_tracking_step_${orderId}`);
      if (saved !== null) {
        const parsed = parseInt(saved, 10);
        if (!isNaN(parsed) && parsed >= 0 && parsed < TRACKING_STEPS.length) {
          return parsed;
        }
      }
    } catch {}
    return 1; // Default to step 1 (Preparing in Atelier)
  });

  const [isAutoPlaying, setIsAutoPlaying] = useState(false);
  const [copied, setCopied] = useState(false);

  // Load Shipping Information saved at checkout
  const shippingInfo = useMemo(() => {
    try {
      const raw = localStorage.getItem(`order_shipping_${orderId}`);
      if (raw) return JSON.parse(raw);
    } catch {}
    return null;
  }, [orderId]);

  // Load order details
  useEffect(() => {
    let active = true;
    if (!user) {
      setLoading(false);
      return () => {
        active = false;
      };
    }
    setLoading(true);
    orderService
      .getOrder(orderId)
      .then((res) => {
        if (active) {
          setOrder(res);
          // If the backend shipment already has a status, adjust default step if user hasn't explicitly set one
          const saved = localStorage.getItem(`order_tracking_step_${orderId}`);
          if (saved === null && res && res.shipment?.status) {
            const st = String(res.shipment.status).toUpperCase();
            if (st === "DELIVERED") setSimStep(5);
            else if (st === "DISPATCHED" || st === "IN_TRANSIT") setSimStep(3);
            else if (st === "PREPARING") setSimStep(1);
          }
        }
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load order.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [orderId, user]);

  // Load product thumbnails
  useEffect(() => {
    if (!order || !order.items.length) return;
    const missingIds = order.items
      .map((it) => (it as OrderItem).productId)
      .filter((id) => id && !productsMap[id]);

    if (!missingIds.length) return;

    Promise.all(missingIds.map((id) => productService.getProduct(id).catch(() => null)))
      .then((prods) => {
        setProductsMap((prev) => {
          const next = { ...prev };
          prods.forEach((p) => {
            if (p?.id) next[p.id] = p;
          });
          return next;
        });
      })
      .catch(() => {});
  }, [order]);

  // Save simStep to localStorage
  const handleSetStep = (nextStep: number) => {
    const clamped = Math.max(0, Math.min(TRACKING_STEPS.length - 1, nextStep));
    setSimStep(clamped);
    try {
      localStorage.setItem(`order_tracking_step_${orderId}`, clamped.toString());
    } catch {}
  };

  // Auto-simulation timer
  useEffect(() => {
    if (!isAutoPlaying) return;
    const timer = setInterval(() => {
      setSimStep((prev) => {
        if (prev >= TRACKING_STEPS.length - 1) {
          setIsAutoPlaying(false);
          return prev;
        }
        const next = prev + 1;
        try {
          localStorage.setItem(`order_tracking_step_${orderId}`, next.toString());
        } catch {}
        return next;
      });
    }, 2800);

    return () => clearInterval(timer);
  }, [isAutoPlaying, orderId]);

  const handleCopyTracking = (code: string) => {
    if (navigator?.clipboard?.writeText) {
      navigator.clipboard.writeText(code).then(() => {
        setCopied(true);
        setTimeout(() => setCopied(false), 2000);
      });
    }
  };

  const token = authService.getToken();
  if (loading || (token && !user)) return <Loading label="Loading delivery tracking..." />;
  if (!user && !token) {
    return (
      <EmptyState
        title="Sign in to track this shipment."
        detail="Shipment tracking belongs to your authenticated Clothify account."
        action="Sign in"
        to={`/login?next=%2Faccount%2Forders%2F${encodeURIComponent(orderId)}%2Ftrack`}
      />
    );
  }
  if (error) return <ErrorMessage>{error}</ErrorMessage>;
  if (!order) {
    return (
      <EmptyState
        title="Order not found."
        detail="The requested order could not be located."
        action="My Orders"
        to="/account/orders"
      />
    );
  }

  const shortId = formatShortOrderId(order.id);
  const currentStepInfo = TRACKING_STEPS[simStep];
  const isDelivered = simStep === TRACKING_STEPS.length - 1;

  // Carrier and tracking details
  const carrierName = order.shipment?.carrier_name || "FashionExpress / Kerry";
  const trackingNumber =
    order.shipment?.tracking_number ||
    `TH-CLF-${order.id.replace(/-/g, "").slice(0, 9).toUpperCase()}`;

  // Recipient details
  const recipientName =
    shippingInfo?.name ||
    (shippingInfo?.firstName ? `${shippingInfo.firstName} ${shippingInfo.lastName || ""}`.trim() : null) ||
    user?.name ||
    "Clothify Valued Buyer";

  const recipientPhone = shippingInfo?.phone || "081-234-5678";
  const recipientAddress =
    shippingInfo?.address || shippingInfo?.details
      ? `${shippingInfo.address || ""} ${shippingInfo.details || ""} ${shippingInfo.city || ""} ${shippingInfo.postalCode || ""}`.trim()
      : "123/45 ถนนสุขุมวิท แขวงคลองเตย เขตคลองเตย กรุงเทพมหานคร 10110";

  const progressPercent = Math.round((simStep / (TRACKING_STEPS.length - 1)) * 100);

  return (
    <div className="mx-auto max-w-5xl px-4 sm:px-8 py-8 sm:py-12 md:py-16">
      {/* Back to Order Details Navigation */}
      <div className="mb-6">
        <Link
          to={`/account/orders/${order.id}`}
          className="inline-flex items-center gap-1.5 text-xs uppercase tracking-wider text-ink/60 hover:text-ink transition font-medium"
        >
          ← Back to Order Details ({shortId})
        </Link>
      </div>

      {/* Header Banner */}
      <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 pb-6 border-b border-borderIvory">
        <div>
          <div className="flex items-center gap-2">
            <span className="eyebrow tracking-[0.2em] text-[#8B5E3C]">SIMULATED TRACKING</span>
            <span className="inline-flex items-center px-2 py-0.5 rounded text-[10px] font-medium bg-[#E8EDE6] text-[#475240] border border-[#DDD8CE]/60">
              ● Live Delivery System
            </span>
          </div>
          <h1 className="mt-1 font-display text-2xl sm:text-3xl md:text-4xl text-ink font-normal tracking-tight">
            ติดตามสถานะการจัดส่งสินค้า
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 sm:gap-3 text-xs text-ink/65">
            <span className="font-mono font-semibold text-ink bg-white border border-borderIvory px-2.5 py-0.5 rounded">
              {shortId}
            </span>
            <span>·</span>
            <span>ผู้รับ: <strong className="text-ink font-medium">{recipientName}</strong></span>
          </div>
        </div>

        {/* Live Status Badge */}
        <div className="flex items-center gap-3">
          <div className={`px-4 py-2 rounded-full border text-xs font-medium uppercase tracking-wider flex items-center gap-2 ${
            isDelivered
              ? "bg-[#EFF3EB] text-[#4A5D43] border-[#D5E0CF]"
              : "bg-[#FBF6ED] text-[#8A622A] border-[#E8DCB5]"
          }`}>
            <span className="text-base">{currentStepInfo.icon}</span>
            <span>{currentStepInfo.labelTh}</span>
          </div>
        </div>
      </div>

      {/* Simulation Controls Toolbar (แผงควบคุมจำลองสถานะ) */}
      <div className="mt-6 rounded-xl border border-[#D5CEBF] bg-[#F7F4EE] p-4 sm:p-5 shadow-sm">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3.5 border-b border-[#E5DFD5]">
          <div className="flex items-center gap-2.5">
            <span className="text-lg">🎮</span>
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-ink">
                แผงควบคุมการจำลองสถานะจัดส่ง (Simulation Controller)
              </h3>
              <p className="text-[11px] text-ink/60">
                คุณสามารถกดจำลองสถานะทีละขั้นตอน หรือกดเล่นอัตโนมัติเพื่อดูการอัปเดตแบบสด
              </p>
            </div>
          </div>

          {/* Action Buttons */}
          <div className="flex items-center gap-2 self-start sm:self-auto flex-wrap">
            <button
              type="button"
              onClick={() => handleSetStep(simStep - 1)}
              disabled={simStep === 0}
              className="px-3 py-1.5 text-xs font-medium bg-white border border-borderIvory text-ink hover:bg-ink hover:text-white disabled:opacity-30 disabled:pointer-events-none rounded transition shadow-xs"
            >
              ⏪ ย้อนกลับ
            </button>
            <button
              type="button"
              onClick={() => handleSetStep(simStep + 1)}
              disabled={simStep === TRACKING_STEPS.length - 1}
              className="px-3 py-1.5 text-xs font-medium bg-white border border-borderIvory text-ink hover:bg-ink hover:text-white disabled:opacity-30 disabled:pointer-events-none rounded transition shadow-xs"
            >
              ⏩ สถานะถัดไป
            </button>
            <button
              type="button"
              onClick={() => setIsAutoPlaying(!isAutoPlaying)}
              className={`px-3.5 py-1.5 text-xs font-medium rounded transition shadow-xs flex items-center gap-1.5 ${
                isAutoPlaying
                  ? "bg-amber-600 text-white animate-pulse"
                  : "bg-ink text-[#F6F3ED] hover:bg-ink/85"
              }`}
            >
              {isAutoPlaying ? "⏸️ หยุดชั่วคราว" : "▶️ เล่นจำลองอัตโนมัติ"}
            </button>
            <button
              type="button"
              onClick={() => {
                setIsAutoPlaying(false);
                handleSetStep(0);
              }}
              title="รีเซ็ตสถานะกลับไปเริ่มต้น"
              className="px-2.5 py-1.5 text-xs font-medium text-ink/60 hover:text-ink hover:bg-white rounded transition border border-transparent hover:border-borderIvory"
            >
              🔄 รีเซ็ต
            </button>
          </div>
        </div>

        {/* Quick Jump Step Pills */}
        <div className="mt-3.5 grid grid-cols-2 sm:grid-cols-6 gap-2">
          {TRACKING_STEPS.map((step, idx) => {
            const isCurrent = idx === simStep;
            const isPassed = idx < simStep;
            return (
              <button
                key={step.key}
                type="button"
                onClick={() => {
                  setIsAutoPlaying(false);
                  handleSetStep(idx);
                }}
                className={`px-2.5 py-2 rounded text-left transition flex flex-col justify-between border ${
                  isCurrent
                    ? "bg-ink text-[#F6F3ED] border-ink shadow-sm"
                    : isPassed
                      ? "bg-white text-ink/80 border-[#C9DEBE] hover:border-ink"
                      : "bg-white/60 text-ink/40 border-borderIvory hover:bg-white"
                }`}
              >
                <div className="flex items-center justify-between w-full">
                  <span className="text-xs font-mono font-bold">#{idx + 1}</span>
                  <span className="text-sm">{step.icon}</span>
                </div>
                <span className="text-[11px] font-medium truncate mt-1">{step.labelTh}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Main Grid: Visual Stepper + Courier Info */}
      <div className="mt-8 grid grid-cols-1 lg:grid-cols-[1fr_360px] gap-8 items-start">
        {/* Left Column: Tracking Timeline & Milestones */}
        <div className="space-y-6">
          {/* Progress Bar & Current Status Announcement */}
          <div className="border border-borderIvory bg-white/80 p-6 sm:p-7 shadow-[0_2px_12px_rgba(0,0,0,0.02)] rounded-xl">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-ink/60">
                สถานะการจัดส่งโดยรวม
              </span>
              <span className="text-xs font-mono font-bold text-ink">
                {progressPercent}% สำเร็จ
              </span>
            </div>

            {/* Visual Progress Bar */}
            <div className="h-2.5 w-full bg-[#EAE5DC] rounded-full overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-ink via-[#4A5D43] to-emerald-600 transition-all duration-700 ease-out"
                style={{ width: `${progressPercent}%` }}
              />
            </div>

            {/* Current Step Highlight Box */}
            <div className="mt-6 p-4 rounded-lg bg-[#FAF8F5] border border-borderIvory flex items-start gap-4">
              <div className="w-12 h-12 rounded-full bg-[#E8EDE6] text-2xl flex items-center justify-center shrink-0 border border-[#D5E0CF]">
                {currentStepInfo.icon}
              </div>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <h2 className="font-display text-lg text-ink font-medium">
                    {currentStepInfo.labelTh}
                  </h2>
                  <span className="text-xs font-sans text-ink/50">({currentStepInfo.label})</span>
                </div>
                <p className="mt-1 text-xs text-ink/75 leading-relaxed">
                  {currentStepInfo.descriptionTh}
                </p>
                <div className="mt-2.5 flex flex-wrap items-center gap-3 text-[11px] text-ink/60">
                  <span>📍 {currentStepInfo.locationTh}</span>
                  <span>·</span>
                  <span>🕒 {computeStepTimestamp(order.createdAt, currentStepInfo.offsetMinutes)}</span>
                </div>
              </div>
            </div>

            {/* Vertical Interactive Timeline */}
            <div className="mt-8 relative pl-6 sm:pl-8 before:absolute before:left-3 sm:before:left-4 before:top-3 before:bottom-3 before:w-0.5 before:bg-[#E2DDD3]">
              <div className="space-y-7">
                {TRACKING_STEPS.map((step, idx) => {
                  const isCurrent = idx === simStep;
                  const isPassed = idx < simStep;

                  return (
                    <div key={step.key} className="relative flex items-start gap-4">
                      {/* Timeline Dot */}
                      <div
                        className={`absolute -left-6 sm:-left-8 top-0.5 w-6 sm:w-8 h-6 sm:h-8 rounded-full flex items-center justify-center text-xs font-bold transition-all duration-300 ${
                          isCurrent
                            ? "bg-ink text-[#F6F3ED] ring-4 ring-[#EAE5DC] shadow-sm scale-110"
                            : isPassed
                              ? "bg-emerald-600 text-white"
                              : "bg-white border-2 border-[#D5CEBF] text-ink/30"
                        }`}
                      >
                        {isPassed ? "✓" : isCurrent ? step.icon : idx + 1}
                      </div>

                      {/* Content */}
                      <div className="flex-1 min-w-0">
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1">
                          <h4
                            className={`text-sm font-medium ${
                              isCurrent
                                ? "text-ink font-semibold"
                                : isPassed
                                  ? "text-ink"
                                  : "text-ink/40"
                            }`}
                          >
                            {step.labelTh} <span className="text-xs font-normal text-ink/50">({step.label})</span>
                          </h4>
                          <span className="text-[11px] font-mono text-ink/50">
                            {computeStepTimestamp(order.createdAt, step.offsetMinutes)}
                          </span>
                        </div>
                        <p
                          className={`mt-0.5 text-xs leading-relaxed ${
                            isCurrent
                              ? "text-ink/80"
                              : isPassed
                                ? "text-ink/65"
                                : "text-ink/35"
                          }`}
                        >
                          {step.descriptionTh}
                        </p>
                        <p className="mt-1 text-[11px] text-ink/50">
                          สถานที่: {step.locationTh}
                        </p>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Active Courier Driver Card (Appears on OUT_FOR_DELIVERY / DELIVERED) */}
          {simStep >= 4 && (
            <div className="border border-emerald-200 bg-[#F4F8F2] p-5 sm:p-6 rounded-xl shadow-xs">
              <div className="flex items-center gap-4">
                <div className="w-14 h-14 rounded-full bg-white border border-[#D5E0CF] text-2xl flex items-center justify-center shrink-0 shadow-sm">
                  🛵
                </div>
                <div className="min-w-0 flex-1">
                  <span className="text-[10px] uppercase tracking-wider font-semibold text-emerald-800 block">
                    พนักงานจัดส่งพัสดุของคุณ (Assigned Courier)
                  </span>
                  <h3 className="font-display text-base text-ink font-medium mt-0.5">
                    นายสมชาย มีสุข (Somchai Meesook)
                  </h3>
                  <p className="text-xs text-ink/65 mt-0.5">
                    ยานพาหนะ: รถมอเตอร์ไซค์ Honda Wave (ทะเบียน 1กข-4921 กทม.)
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => alert("ระบบจำลอง: ได้ทำการเชื่อมต่อสายโทรศัพท์ไปยังคุณสมชาย เรียบร้อยแล้ว (Simulated Phone Call)")}
                  className="px-3.5 py-2 text-xs font-semibold bg-emerald-700 text-white rounded hover:bg-emerald-800 transition shrink-0 shadow-xs"
                >
                  📞 โทรติดต่อ
                </button>
              </div>
            </div>
          )}

          {/* Items in this Package */}
          <div className="border border-borderIvory bg-white/80 p-5 sm:p-6 rounded-xl shadow-[0_2px_12px_rgba(0,0,0,0.02)]">
            <h3 className="font-display text-lg text-ink font-normal pb-3 border-b border-borderIvory/70">
              สินค้าในพัสดุนี้ ({order.items.length} รายการ)
            </h3>
            <div className="divide-y divide-borderIvory/70 mt-2">
              {order.items.map((item, idx) => {
                const prod = productsMap[item.productId];
                const name = prod?.name || (item as any).productName || "Product item";
                const img = prod?.imageUrl;
                const variant = item.variantKey || (item as any).variant_key;

                return (
                  <div key={item.id || idx} className="py-3 flex items-center gap-3.5">
                    {img ? (
                      <img
                        src={img}
                        alt={name}
                        className="w-14 h-16 object-cover border border-borderIvory bg-[#ECE8E1] rounded shrink-0"
                      />
                    ) : (
                      <div className="w-14 h-16 bg-[#ECE8E1] rounded flex items-center justify-center text-xs text-ink/40 shrink-0">
                        Piece
                      </div>
                    )}
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium text-ink truncate">{name}</p>
                      {variant && (
                        <p className="text-xs text-ink/60 uppercase">Variant: {variant}</p>
                      )}
                      <p className="text-xs text-ink/50 mt-0.5">
                        จำนวน: {item.quantity} × {money(item.unitPrice)}
                      </p>
                    </div>
                    <div className="text-sm font-semibold text-ink">
                      {money((item.quantity || 1) * (item.unitPrice || 0))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right Column: Tracking Metadata, Shipping Address, Carrier Info */}
        <div className="space-y-6">
          {/* Tracking Number & Carrier Card */}
          <div className="border border-borderIvory bg-[#FBF9F5] p-5 sm:p-6 rounded-xl shadow-[0_2px_12px_rgba(0,0,0,0.02)]">
            <h3 className="font-display text-base text-ink font-medium pb-3 border-b border-borderIvory/70">
              ข้อมูลบริษัทขนส่ง
            </h3>

            <div className="mt-4 space-y-4 text-xs">
              <div>
                <span className="text-ink/50 uppercase tracking-wider block text-[10px]">
                  Carrier / บริษัทขนส่ง
                </span>
                <span className="font-medium text-ink text-sm mt-0.5 block">
                  {carrierName}
                </span>
              </div>

              <div>
                <span className="text-ink/50 uppercase tracking-wider block text-[10px]">
                  Tracking Number / เลขพัสดุ
                </span>
                <div className="mt-1 flex items-center gap-2">
                  <span className="font-mono font-bold text-ink bg-white border border-borderIvory px-2.5 py-1 rounded text-xs select-all">
                    {trackingNumber}
                  </span>
                  <button
                    type="button"
                    onClick={() => handleCopyTracking(trackingNumber)}
                    className="px-2 py-1 text-[11px] font-medium bg-white border border-borderIvory text-ink hover:bg-ink hover:text-white rounded transition shadow-xs"
                  >
                    {copied ? "✓ คัดลอกแล้ว" : "คัดลอก"}
                  </button>
                </div>
              </div>

              <div>
                <span className="text-ink/50 uppercase tracking-wider block text-[10px]">
                  Estimated Delivery / กำหนดส่งโดยประมาณ
                </span>
                <span className="font-medium text-ink mt-0.5 block">
                  {computeStepTimestamp(order.createdAt, 765)}
                </span>
              </div>
            </div>
          </div>

          {/* Shipping Recipient Address Card */}
          <div className="border border-borderIvory bg-white/80 p-5 sm:p-6 rounded-xl shadow-[0_2px_12px_rgba(0,0,0,0.02)]">
            <h3 className="font-display text-base text-ink font-medium pb-3 border-b border-borderIvory/70">
              ที่อยู่จัดส่งพัสดุ (Shipping Details)
            </h3>

            <div className="mt-4 space-y-3 text-xs leading-relaxed">
              <div>
                <span className="text-ink/50 uppercase tracking-wider block text-[10px]">
                  ชื่อผู้รับ
                </span>
                <span className="font-medium text-ink mt-0.5 block text-sm">
                  {recipientName}
                </span>
              </div>

              <div>
                <span className="text-ink/50 uppercase tracking-wider block text-[10px]">
                  เบอร์โทรศัพท์
                </span>
                <span className="font-mono text-ink mt-0.5 block">
                  {recipientPhone}
                </span>
              </div>

              <div>
                <span className="text-ink/50 uppercase tracking-wider block text-[10px]">
                  ที่อยู่ปลายทาง
                </span>
                <p className="text-ink/80 mt-0.5">
                  {recipientAddress}
                </p>
              </div>
            </div>
          </div>

          {/* Help & Support Card */}
          <div className="border border-borderIvory bg-[#FAF8F5] p-5 rounded-xl text-xs space-y-2.5">
            <h4 className="font-semibold uppercase tracking-wider text-ink text-[11px]">
              มีคำถามเกี่ยวกับการจัดส่ง?
            </h4>
            <p className="text-ink/65 leading-relaxed text-[11px]">
              หากพัสดุล่าช้าหรือมีข้อสอบถามเกี่ยวกับสถานะ คุณสามารถส่งข้อความสอบถามทางร้านค้า หรือติดต่อศูนย์ช่วยเหลือ Clothify Concierge ได้ตลอด 24 ชั่วโมง
            </p>
            <div className="pt-2">
              <Link
                to={`/account/orders/${order.id}`}
                className="button-secondary w-full text-xs py-2 text-center block"
              >
                ดูรายละเอียดใบสั่งซื้อ
              </Link>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
