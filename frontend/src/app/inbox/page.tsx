"use client";

import { useQuery } from '@tanstack/react-query';
import axios from 'axios';
import { useState, useCallback } from 'react';
import { useStore } from '@/store';
import { RefreshCw, Play, Filter, ChevronLeft, ChevronRight, Inbox as InboxIcon } from 'lucide-react';
import { PreviewModal } from '@/components/PreviewModal';
import { cn } from '@/lib/utils';

const PAGE_SIZE = 50;

export default function Inbox() {
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [page, setPage] = useState(1);
  const setProgress = useStore(state => state.setProgress);

  // Preview modal state
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewData, setPreviewData] = useState<any>(null);
  const [previewTitle, setPreviewTitle] = useState('');
  const [previewLoading, setPreviewLoading] = useState(false);

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['emails', statusFilter, page],
    queryFn: async () => {
      const res = await axios.get(`http://localhost:8000/api/emails?status=${statusFilter}&limit=${PAGE_SIZE}&page=${page}`);
      return res.data; // { emails: [], total: 0 }
    }
  });

  const handleSync = async () => {
    setProgress(0.5, 'Syncing emails... Please wait.');
    try {
      await axios.post('http://localhost:8000/api/emails/sync');
      refetch();
    } catch (err) {
      console.error(err);
    } finally {
      setProgress(0, '');
    }
  };

  const handleWorkflow = async () => {
    setProgress(1.0, 'Running Workflow... This may take a while.');
    const { setChatOpen, addChatMessage, updateLastMessage } = useStore.getState();
    setChatOpen(true);
    addChatMessage({ role: 'assistant', content: '⚙️ **Starting Workflow...**\n' });
    
    try {
      const res = await fetch('http://localhost:8000/api/workflow/run', { method: 'POST' });
      if (!res.body) throw new Error('No response body');
      
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const chunk = decoder.decode(value);
        updateLastMessage(prev => prev + chunk);
      }
      refetch();
    } catch (err) {
      console.error(err);
      updateLastMessage(prev => prev + "\n\n*(Failed to run workflow. Please check the backend.)*");
    } finally {
      setProgress(0, '');
    }
  };

  const handleRowClick = useCallback(async (emailId: string, subject: string) => {
    setPreviewOpen(true);
    setPreviewTitle(subject || '(No Subject)');
    setPreviewLoading(true);
    setPreviewData(null);
    try {
      const res = await axios.get(`http://localhost:8000/api/emails/${encodeURIComponent(emailId)}`);
      setPreviewData(res.data);
    } catch (err) {
      console.error('Failed to load email detail:', err);
      setPreviewData(null);
    } finally {
      setPreviewLoading(false);
    }
  }, []);

  const totalPages = data ? Math.ceil(data.total / PAGE_SIZE) : 1;

  return (
    <div className="animate-in fade-in slide-in-from-bottom-4 duration-500 h-full flex flex-col">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h2 className="text-3xl font-light tracking-wide text-sky-400" style={{ fontFamily: 'Georgia, serif' }}>
            Inbox:
          </h2>
          <p className="text-sm text-slate-400 mt-1">
            Total emails: <span className="text-slate-200 font-medium">{data?.total ?? 0}</span>
          </p>
        </div>
        
        <div className="flex items-center gap-4">
          <div className="relative">
            <Filter size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <select 
              value={statusFilter}
              onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}
              className="bg-slate-900 border border-slate-700 text-sm rounded-lg pl-9 pr-4 py-2 text-slate-200 focus:outline-none focus:ring-2 focus:ring-sky-500/50 appearance-none cursor-pointer"
            >
              <option value="ALL">All</option>
              <option value="APPROVED">Approved</option>
              <option value="REJECTED">Rejected</option>
              <option value="PRE-PROCESSED">Pre-processed</option>
            </select>
          </div>

          <button 
            onClick={handleSync}
            className="flex items-center gap-2 bg-slate-800 hover:bg-slate-700 text-slate-200 px-4 py-2 rounded-lg text-sm font-medium transition-colors border border-slate-700"
          >
            <RefreshCw size={16} className={isLoading ? "animate-spin" : ""} />
            Sync &amp; Refresh
          </button>
          
          <button 
            onClick={handleWorkflow}
            className="flex items-center gap-2 bg-sky-500 hover:bg-sky-400 text-slate-950 px-4 py-2 rounded-lg text-sm font-bold transition-colors shadow-lg shadow-sky-500/20"
          >
            <Play size={16} fill="currentColor" />
            Run Workflow
          </button>
        </div>
      </div>

      <div className="bg-slate-900 border border-slate-800 rounded-2xl flex-1 flex flex-col overflow-hidden">
        {isLoading ? (
          <div className="flex-1 flex items-center justify-center">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-sky-500"></div>
          </div>
        ) : error ? (
          <div className="flex-1 flex items-center justify-center text-rose-400">Failed to load emails</div>
        ) : (
          <>
            <div className="flex-1 overflow-auto">
              <table className="w-full text-sm text-left">
                <thead className="bg-slate-800/50 text-slate-400 font-medium sticky top-0 backdrop-blur-md">
                  <tr>
                    <th className="px-6 py-4 font-medium">Date</th>
                    <th className="px-6 py-4 font-medium">Sender</th>
                    <th className="px-6 py-4 font-medium">Subject</th>
                    <th className="px-6 py-4 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/50">
                  {data?.emails?.map((row: any, i: number) => (
                    <tr 
                      key={i} 
                      className="hover:bg-slate-800/30 transition-colors cursor-pointer group"
                      onClick={() => handleRowClick(row.id, row.subject)}
                    >
                      <td className="px-6 py-4 text-slate-400 whitespace-nowrap group-hover:text-slate-300">
                        {new Date(row.date).toLocaleString(undefined, {
                          month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'
                        })}
                      </td>
                      <td className="px-6 py-4 text-slate-300 max-w-[200px] truncate">
                        {row.sender || 'Unknown'}
                      </td>
                      <td className="px-6 py-4 text-slate-200 max-w-[400px] truncate font-medium group-hover:text-sky-400 transition-colors">
                        {row.subject || '(No Subject)'}
                      </td>
                      <td className="px-6 py-4">
                        <span className={cn(
                          "px-2.5 py-1 rounded-full text-xs font-semibold border",
                          row.status === 'APPROVED' ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/20" :
                          row.status === 'PRE-PROCESSED' ? "bg-amber-500/10 text-amber-400 border-amber-500/20" :
                          row.status === 'REJECTED' ? "bg-rose-500/10 text-rose-400 border-rose-500/20" :
                          "bg-slate-500/10 text-slate-400 border-slate-500/20"
                        )}>
                          {row.status || 'UNKNOWN'}
                        </span>
                      </td>
                    </tr>
                  ))}
                  {(!data || !data.emails || data.emails.length === 0) && (
                    <tr>
                      <td colSpan={4} className="px-6 py-24 text-center text-slate-500">
                        <InboxIcon size={48} className="mx-auto mb-4 opacity-20" />
                        <p>No emails found matching the current filter.</p>
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
            
            <div className="bg-slate-800/50 border-t border-slate-800 p-4 flex items-center justify-between">
              <span className="text-sm text-slate-400">
                Showing page {page} of {totalPages || 1}
              </span>
              <div className="flex gap-2">
                <button
                  onClick={() => setPage(p => Math.max(1, p - 1))}
                  disabled={page === 1}
                  className="p-2 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                >
                  <ChevronLeft size={18} />
                </button>
                <button
                  onClick={() => setPage(p => Math.min(totalPages, p + 1))}
                  disabled={page >= totalPages}
                  className="p-2 rounded bg-slate-800 text-slate-300 hover:bg-slate-700 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                >
                  <ChevronRight size={18} />
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Preview Modal */}
      <PreviewModal
        isOpen={previewOpen}
        onClose={() => setPreviewOpen(false)}
        title={previewTitle}
        type="email"
        data={previewData}
        isLoading={previewLoading}
      />
    </div>
  );
}
