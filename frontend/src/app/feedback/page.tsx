"use client";

import { useState } from "react";
import { apiRequest, ApiError } from "@/lib/api";
import { ErrorBanner, PageHeader, SuccessBanner } from "@/components/ui";

export default function FeedbackPage() {
  const [rating, setRating] = useState(5);
  const [category, setCategory] = useState("handover");
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await apiRequest("/api/v1/feedback", {
        method: "POST",
        body: JSON.stringify({ rating, category, comment: comment.trim() }),
      });
      setComment("");
      setSuccess("Thank you! Your feedback was recorded for the pilot review.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Sign in first to submit feedback.");
    }
  }

  return (
    <div className="mx-auto max-w-xl space-y-6">
      <PageHeader
        eyebrow="Pilot Feedback"
        title="Share Your Experience"
        description="Tell us how well matching, verification, or handover worked. Do not include personal contact details or ID numbers."
      />
      <form onSubmit={onSubmit} className="card space-y-4">
        {error ? <ErrorBanner message={error} /> : null}
        {success ? <SuccessBanner message={success} /> : null}
        <div>
          <label htmlFor="fb-rating" className="label">
            Overall rating (1 = poor, 5 = excellent)
          </label>
          <select
            id="fb-rating"
            className="input"
            value={rating}
            onChange={(e) => setRating(Number(e.target.value))}
          >
            {[5, 4, 3, 2, 1].map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="fb-cat" className="label">
            Topic
          </label>
          <select
            id="fb-cat"
            className="input"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            <option value="handover">Handover</option>
            <option value="matching">Matching</option>
            <option value="verification">Verification</option>
            <option value="venue">Verified venue</option>
            <option value="general">General</option>
          </select>
        </div>
        <div>
          <label htmlFor="fb-comment" className="label">
            Comments (optional, no PII)
          </label>
          <textarea
            id="fb-comment"
            rows={4}
            className="input"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
        </div>
        <button type="submit" className="btn-primary w-full">
          Submit feedback
        </button>
      </form>
    </div>
  );
}
