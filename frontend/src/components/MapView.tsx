"use client";

import { useEffect, useRef, useState } from "react";

export interface MapPin {
  id: string;
  label: string;
  sublabel?: string;
  latitude: number;
  longitude: number;
  exact?: boolean;
  href?: string;
}

interface MapViewProps {
  pins: MapPin[];
  center?: [number, number];
  zoom?: number;
  onSelectCoords?: (lat: number, lng: number) => void;
  heightClass?: string;
}

export function MapView({
  pins,
  center = [12.9716, 77.5946],
  zoom = 12,
  onSelectCoords,
  heightClass = "h-80",
}: MapViewProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!containerRef.current) return;
    let disposed = false;
    let cleanup: (() => void) | undefined;

    (async () => {
      try {
        const L = await import("leaflet");
        if (disposed || !containerRef.current) return;

        const map = L.map(containerRef.current, {
          center,
          zoom,
          keyboard: true,
          scrollWheelZoom: false,
        });

        const tileLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
          attribution: "&copy; OpenStreetMap contributors",
          maxZoom: 18,
        });
        tileLayer.on("tileerror", () => {
          // Graceful fallback notice without breaking list view
          setFailed(true);
        });
        tileLayer.addTo(map);

        pins.forEach((pin) => {
          const marker = L.circleMarker([pin.latitude, pin.longitude], {
            radius: pin.exact ? 8 : 11,
            color: pin.exact ? "#047857" : "#0f766e",
            fillColor: pin.exact ? "#10b981" : "#5eead4",
            fillOpacity: pin.exact ? 0.9 : 0.45,
            weight: 2,
          }).addTo(map);
          const detail = pin.exact
            ? "Verified venue drop-off counter"
            : "Approximate area (exact location hidden for privacy)";
          marker.bindPopup(
            `<strong>${pin.label.replace(/</g, "&lt;")}</strong><br/>` +
              `${(pin.sublabel || "").replace(/</g, "&lt;")}<br/>` +
              `<small>${detail}</small>`,
          );
        });

        if (onSelectCoords) {
          map.on("click", (ev: { latlng: { lat: number; lng: number } }) => {
            onSelectCoords(
              Number(ev.latlng.lat.toFixed(6)),
              Number(ev.latlng.lng.toFixed(6)),
            );
          });
        }

        cleanup = () => {
          map.remove();
        };
      } catch {
        setFailed(true);
      }
    })();

    return () => {
      disposed = true;
      if (cleanup) cleanup();
    };
  }, [center, zoom, pins, onSelectCoords]);

  return (
    <div className="space-y-2">
      <div
        ref={containerRef}
        role="region"
        aria-label="Interactive OpenStreetMap view of approximate item and venue locations"
        className={`w-full overflow-hidden rounded-xl border border-slate-200 bg-slate-100 ${heightClass}`}
      />
      {failed ? (
        <p className="rounded-lg bg-amber-50 p-2.5 text-xs text-amber-900">
          Map tiles could not be loaded right now (offline or blocked). Use the list view below —
          all search filters and results remain available.
        </p>
      ) : (
        <p className="text-xs text-slate-500">
          Map powered by OpenStreetMap (no tracking, no paid API key). Non-venue item pins are
          rounded (~1.1 km) to protect exact private locations.
        </p>
      )}
    </div>
  );
}
