import { DocumentReview } from "@/components/DocumentReview";

interface DocumentPageProps {
  params: Promise<{ id: string }>;
}

export default async function DocumentPage({ params }: DocumentPageProps) {
  const { id } = await params;
  return <DocumentReview documentId={id} />;
}
