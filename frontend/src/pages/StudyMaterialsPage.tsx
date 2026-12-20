import { useCallback, useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useLocation, useNavigate } from 'react-router-dom';
import { FolderOpen } from 'lucide-react';

import { DocumentList } from '@/components/materials/DocumentList';
import { DocumentUploader } from '@/components/materials/DocumentUploader';
import { DocumentWorkspace } from '@/components/materials/DocumentWorkspace';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { useDocuments } from '@/hooks/useDocuments';
import { api } from '@/services/api';
import type { DocumentStatus, StudyDocument } from '@/types/api';
import { errorMessage } from '@/utils/materials';

const PAGE_STEP = 20;
const MAX_LIMIT = 50;

interface MaterialsLocationState {
  documentId?: string;
}

export function StudyMaterialsPage() {
  const { session, userId } = useAuth();
  const token = session?.access_token ?? null;
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const toast = useToast();

  const [selectedDocument, setSelectedDocument] = useState<StudyDocument | null>(null);
  const [statusFilter, setStatusFilter] = useState<DocumentStatus | ''>('');
  const [limit, setLimit] = useState(PAGE_STEP);
  const clearedDeepLink = useRef(false);

  const documentsQuery = useDocuments({
    limit,
    offset: 0,
    status: statusFilter || undefined,
  });

  // Deep link from a citation / the assistant: /materials with state.documentId.
  const deepLinkId = (location.state as MaterialsLocationState | null)?.documentId ?? null;
  const deepLinkQuery = useQuery({
    queryKey: ['document', userId, deepLinkId],
    queryFn: () => api.getDocument(token as string, deepLinkId as string),
    enabled: Boolean(deepLinkId && token && userId && !selectedDocument),
    staleTime: 0,
    retry: false,
  });

  useEffect(() => {
    if (deepLinkQuery.data && !selectedDocument) {
      setSelectedDocument(deepLinkQuery.data);
    }
  }, [deepLinkQuery.data, selectedDocument]);

  useEffect(() => {
    if (!deepLinkId || !deepLinkQuery.isError || clearedDeepLink.current) return;
    clearedDeepLink.current = true;
    toast.error('Document unavailable', errorMessage(deepLinkQuery.error));
    navigate(location.pathname, { replace: true, state: null });
  }, [deepLinkId, deepLinkQuery.isError, deepLinkQuery.error, navigate, location.pathname, toast]);

  const refreshList = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ['documents', userId] });
  }, [queryClient, userId]);

  const handleUploaded = useCallback(
    (document: StudyDocument) => {
      refreshList();
      setSelectedDocument(document);
    },
    [refreshList],
  );

  const handleOpen = useCallback((document: StudyDocument) => {
    setSelectedDocument(document);
  }, []);

  const handleAsk = useCallback(
    (document: StudyDocument) => {
      toast.info('Opening AI Assistant', `${document.filename} will ground your answers.`);
      navigate('/assistant', { state: { documentIds: [document.id] } });
    },
    [navigate, toast],
  );

  const handleBack = useCallback(() => {
    setSelectedDocument(null);
    refreshList();
  }, [refreshList]);

  const handleStatusFilterChange = (value: DocumentStatus | '') => {
    setStatusFilter(value);
    setLimit(PAGE_STEP);
  };

  const documents = documentsQuery.data?.items ?? [];
  const total = documentsQuery.data?.total ?? 0;

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-3">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
          <FolderOpen className="h-5 w-5" aria-hidden="true" />
        </span>
        <div>
          <h1 className="text-base font-semibold text-fg">My Study Materials</h1>
          <p className="text-sm text-muted">
            Upload your PDF and PPTX notes, generate summaries, flashcards and practice
            questions, and ask the AI Assistant questions grounded in your own documents.
          </p>
        </div>
      </div>

      {selectedDocument ? (
        <DocumentWorkspace
          document={selectedDocument}
          onBack={handleBack}
          onAsk={handleAsk}
        />
      ) : (
        <>
          <DocumentUploader onUploaded={handleUploaded} />
          <DocumentList
            documents={documents}
            total={total}
            limit={limit}
            isLoading={documentsQuery.isLoading}
            isError={documentsQuery.isError}
            error={documentsQuery.error}
            onRetryLoad={() => void documentsQuery.refetch()}
            statusFilter={statusFilter}
            onStatusFilterChange={handleStatusFilterChange}
            onOpen={handleOpen}
            onAsk={handleAsk}
            onChanged={refreshList}
            onDeleted={() => refreshList()}
            onLoadMore={() => setLimit((value) => Math.min(MAX_LIMIT, value + PAGE_STEP))}
            canLoadMore={documents.length < total && limit < MAX_LIMIT}
            isLoadingMore={documentsQuery.isFetching && !documentsQuery.isLoading}
          />
        </>
      )}
    </div>
  );
}
