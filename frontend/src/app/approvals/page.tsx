"use client";

import { useQuery } from '@tanstack/react-query';
import axios from 'axios';
import { useState, useCallback } from 'react';
import { useStore } from '@/store';
import { Send, Globe, X, Filter, Camera, Mail } from 'lucide-react';
import { PreviewModal } from '@/components/PreviewModal';

const getStatusBadge = (status: string) => {
  if (status === 'PENDING_APPROVAL') {
    return <span className="text-xs font-medium px-2.5 py-1 bg-amber-500/10 text-amber-400 rounded-full border border-amber-500/20">Pending</span>;
  }
  if (status === 'APPROVED' || status === 'APPLIED') {
    return <span className="text-xs font-medium px-2.5 py-1 bg-emerald-500/10 text-emerald-400 rounded-full border border-emerald-500/20">Approved / Applied</span>;
  }
  if (status === 'REJECTED') {
    return <span className="text-xs font-medium px-2.5 py-1 bg-rose-500/10 text-rose-400 rounded-full border border-rose-500/20">Rejected</span>;
  }
  return <span className="text-xs font-medium px-2.5 py-1 bg-slate-500/10 text-slate-400 rounded-full border border-slate-500/20">{status}</span>;
};

export default function Approvals() {
  const setProgress = useStore(state => state.setProgress);
  const setChatOpen = useStore(state => state.setChatOpen);
  const addChatMessage = useStore(state => state.addChatMessage);

  // Preview modal state
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewData, setPreviewData] = useState<any>(null);
  const [previewTitle, setPreviewTitle] = useState('');
  const [previewLoading, setPreviewLoading] = useState(false);

  // Screenshot modal state
  const [screenshotOpen, setScreenshotOpen] = useState(false);
  const [screenshotUrl, setScreenshotUrl] = useState('');
  const [screenshotTitle, setScreenshotTitle] = useState('');

  const handleViewScreenshot = useCallback((id: string, title: string) => {
    setScreenshotUrl(`http://localhost:8000/api/approvals/screenshot/${id}`);
    setScreenshotTitle(title);
    setScreenshotOpen(true);
  }, []);

  // Filter state
  const [statusFilter, setStatusFilter] = useState('PENDING_APPROVAL');
  const [accountFilter, setAccountFilter] = useState('ALL');

  const { data: gmailAccountsData } = useQuery({
    queryKey: ['settings', 'gmailAccounts'],
    queryFn: async () => {
      const res = await axios.get('http://localhost:8000/api/settings/gmail/accounts');
      return res.data.accounts || [];
    }
  });

  const { data: allApprovals, isLoading: approvalsLoading } = useQuery({
    queryKey: ['approvals', 'all', statusFilter, accountFilter],
    queryFn: async () => {
      const res = await axios.get(`http://localhost:8000/api/approvals/all?status=${statusFilter}&account=${accountFilter}`);
      return res.data.approvals;
    }
  });

  const sentMails = allApprovals?.filter((a: any) => a.action_type === 'sent_mail' || a.action_type === 'send_email');
  const agentApplies = allApprovals?.filter((a: any) => a.action_type === 'agent_apply');
  const interviews = allApprovals?.filter((a: any) => a.action_type === 'interview');

  const handlePreview = useCallback(async (id: string, title: string) => {
    setPreviewOpen(true);
    setPreviewTitle(title || 'Approval Detail');
    setPreviewLoading(true);
    setPreviewData(null);
    try {
      const res = await axios.get(`http://localhost:8000/api/approvals/${encodeURIComponent(id)}`);
      setPreviewData(res.data);
    } catch (err) {
      console.error('Failed to load approval detail:', err);
      setPreviewData(null);
    } finally {
      setPreviewLoading(false);
    }
  }, []);

  const handleReview = async (type: string, id: string) => {
    const setActiveReviewId = useStore.getState().setActiveReviewId;
    setActiveReviewId(id);
    setChatOpen(true);
    
    addChatMessage({ 
      role: 'user', 
      content: `I want to review ${type === 'email' ? 'email draft' : 'portal application'} with ID: ${id}`
    });
    
    try {
      addChatMessage({ role: 'assistant', content: '' }); // Initial empty message
      
      const res = await fetch('http://localhost:8000/api/chat/start_review', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ approval_id: id, type: type })
      });
      
      const contentType = res.headers.get("content-type");
      if (contentType && contentType.includes("application/json")) {
        const data = await res.json();
        if (data.poll) {
          const ws = new WebSocket(`ws://localhost:8000/ws/logs/${id}`);
          
          ws.onmessage = (event) => {
            const text = event.data;
            if (text === '__DONE__') {
              ws.close();
            } else {
              useStore.getState().updateLastMessage(prev => prev + text);
            }
          };
          
          ws.onerror = (error) => {
            console.error("WebSocket error:", error);
            useStore.getState().updateLastMessage(prev => prev + "\n\n*(WebSocket disconnected. Connection lost.)*");
          };
          
          return;
        }
      }
      
      if (!res.body) throw new Error('No response body');
      
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const chunk = decoder.decode(value);
        useStore.getState().updateLastMessage(prev => prev + chunk);
      }
    } catch (err) {
      console.error(err);
      useStore.getState().updateLastMessage("*(Failed to start review session. Please try again.)*");
    }
  };

  return (
    <div className="animate-in fade-in slide-in-from-bottom-4 duration-500 pb-12">
      <div className="flex items-center justify-between mb-8">
        <div>
          <h2 className="text-3xl font-light tracking-wide text-sky-400" style={{ fontFamily: 'Georgia, serif' }}>
            Action Center
          </h2>
          <p className="text-sm text-slate-400 mt-1">
            Total Pending Approvals: <span className="text-slate-200 font-medium">{allApprovals?.length || 0}</span>
          </p>
        </div>
        
        <div className="flex items-center gap-4">
          <div className="relative">
            <Mail size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <select 
              value={accountFilter}
              onChange={(e) => setAccountFilter(e.target.value)}
              className="bg-slate-900 border border-slate-700 text-sm rounded-lg pl-9 pr-4 py-2 text-slate-200 focus:outline-none focus:ring-2 focus:ring-sky-500/50 appearance-none cursor-pointer max-w-[200px] truncate"
            >
              <option value="ALL">All Accounts</option>
              {gmailAccountsData && gmailAccountsData.map((acc: string) => (
                <option key={acc} value={acc}>{acc === 'legacy' ? 'Legacy Account' : acc}</option>
              ))}
            </select>
          </div>

          <div className="relative">
            <Filter size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <select 
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="bg-slate-900 border border-slate-700 text-sm rounded-lg pl-9 pr-4 py-2 text-slate-200 focus:outline-none focus:ring-2 focus:ring-sky-500/50 appearance-none cursor-pointer"
            >
              <option value="ALL">All Status</option>
              <option value="PENDING_APPROVAL">Pending</option>
              <option value="APPROVED">Applied / Approved</option>
              <option value="REJECTED">Rejected</option>
            </select>
          </div>
        </div>
      </div>

      <div className="space-y-10">
        {/* Email Drafts Section */}
        <section>
          <div className="flex items-center gap-2 mb-4">
            <div className="p-2 bg-indigo-500/10 rounded-lg">
              <Send size={20} className="text-indigo-400" />
            </div>
            <h3 className="text-lg font-semibold text-slate-200">
              {statusFilter === 'PENDING_APPROVAL' ? 'Email Drafts Pending Review' : 'Email Drafts'}
            </h3>
            <span className="ml-2 bg-slate-800 text-slate-300 text-xs py-0.5 px-2.5 rounded-full font-medium">
              {sentMails?.length || 0}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {approvalsLoading ? (
              [1, 2, 3].map(i => (
                <div key={i} className="bg-slate-900 border border-slate-800 rounded-xl p-5 h-40 animate-pulse">
                  <div className="h-4 bg-slate-800 rounded w-3/4 mb-4"></div>
                  <div className="h-3 bg-slate-800 rounded w-1/2 mb-2"></div>
                  <div className="h-3 bg-slate-800 rounded w-5/6"></div>
                </div>
              ))
            ) : sentMails?.map((row: any, i: number) => {
              const payload = JSON.parse(row.payload);
              return (
                <div 
                  key={i} 
                  className="bg-slate-900 border border-slate-800 rounded-xl p-5 hover:border-indigo-500/50 transition-all group flex flex-col cursor-pointer"
                  onClick={() => handlePreview(row.id, payload.draft?.subject || 'Email Draft')}
                >
                  <div className="flex justify-between items-start mb-3">
                    {getStatusBadge(row.status)}
                    <span className="text-xs text-slate-500 font-mono">
                      {row.id.substring(0, 8)}
                    </span>
                  </div>
                  <h4 className="font-semibold text-slate-200 mb-1 break-words">
                    {payload.draft?.subject || 'No Subject'}
                  </h4>
                  <div className="flex-1 flex flex-col gap-1.5 mb-3">
                    <p className="text-sm text-slate-400 break-words">To: {payload.draft?.to || 'Unknown'}</p>
                    {payload.classification?.category && (
                      <span className="text-[11px] font-medium text-indigo-400 bg-indigo-500/10 border border-indigo-500/20 px-2 py-0.5 rounded w-fit">
                        {payload.classification.category}
                      </span>
                    )}
                  </div>
                  
                  <div className="flex gap-2 mt-auto pt-4 border-t border-slate-800/50 opacity-0 group-hover:opacity-100 transition-opacity">
                    {row.status === 'PENDING_APPROVAL' ? (
                      <button 
                        onClick={(e) => { e.stopPropagation(); handleReview('email', row.id); }}
                        className="flex-1 bg-indigo-500 hover:bg-indigo-400 text-slate-950 font-semibold py-1.5 rounded-lg text-sm transition-colors"
                      >
                        Review &amp; Approve
                      </button>
                    ) : (
                      <div className="flex-1 text-center py-1.5 text-xs text-slate-500 italic">No actions available</div>
                    )}
                  </div>
                </div>
              )
            })}
            {sentMails?.length === 0 && (
              <div className="col-span-full py-12 text-center border border-dashed border-slate-800 rounded-xl text-slate-500 bg-slate-900/50">
                No pending email drafts at the moment.
              </div>
            )}
          </div>
        </section>

        {/* Portal Applications Section */}
        <section>
          <div className="flex items-center gap-2 mb-4">
            <div className="p-2 bg-sky-500/10 rounded-lg">
              <Globe size={20} className="text-sky-400" />
            </div>
            <h3 className="text-lg font-semibold text-slate-200">
              {statusFilter === 'PENDING_APPROVAL' ? 'Portal Applications Pending Execution' : 'Portal Applications'}
            </h3>
            <span className="ml-2 bg-slate-800 text-slate-300 text-xs py-0.5 px-2.5 rounded-full font-medium">
              {agentApplies?.length || 0}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {approvalsLoading ? (
               [1, 2].map(i => (
                <div key={i} className="bg-slate-900 border border-slate-800 rounded-xl p-5 h-40 animate-pulse">
                  <div className="h-4 bg-slate-800 rounded w-2/3 mb-4"></div>
                  <div className="h-3 bg-slate-800 rounded w-1/3 mb-2"></div>
                  <div className="h-3 bg-slate-800 rounded w-4/5"></div>
                </div>
              ))
            ) : agentApplies?.map((row: any, i: number) => {
              const payload = JSON.parse(row.payload);
              return (
                <div 
                  key={i} 
                  className="bg-slate-900 border border-slate-800 rounded-xl p-5 hover:border-sky-500/50 transition-all group flex flex-col cursor-pointer"
                  onClick={() => handlePreview(row.id, payload.job_title || payload.email_subject || 'Application')}
                >
                  <div className="flex justify-between items-start mb-3">
                    {getStatusBadge(row.status)}
                    <div className="flex items-center gap-2">
                      {row.has_screenshot && (
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            handleViewScreenshot(row.id, payload.job_title || payload.email_subject || 'Application');
                          }}
                          className="p-1.5 rounded-lg bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 hover:bg-emerald-500/20 transition-colors"
                          title="View application screenshot"
                        >
                          <Camera size={14} />
                        </button>
                      )}
                      <span className="text-xs text-slate-500 font-mono">
                        {row.id.substring(0, 8)}
                      </span>
                    </div>
                  </div>
                  <h4 className="font-semibold text-slate-200 mb-1 break-words">
                    {payload.job_title || payload.email_subject || 'Application'}
                  </h4>
                  <div className="flex-1 flex flex-col gap-1.5 mb-3">
                    <p className="text-sm text-slate-400 break-words">@ {payload.company_name || 'Unknown Company'}</p>
                    {(payload.job_info?.location || payload.suggested_resume) && (
                      <div className="flex items-center gap-1.5 overflow-hidden mt-0.5">
                        {payload.job_info?.location && (
                          <span className="text-[11px] font-medium text-slate-400 bg-slate-800 border border-slate-700 px-2 py-0.5 rounded truncate max-w-[120px]" title={payload.job_info.location}>
                            {payload.job_info.location}
                          </span>
                        )}
                        {payload.suggested_resume && (
                          <span className="text-[11px] font-medium text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 rounded flex-shrink-0">
                            Resume ready
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                  
                  {row.status === 'PENDING_APPROVAL' ? (
                    <div className="flex gap-2 mt-auto pt-4 border-t border-slate-800/50 opacity-0 group-hover:opacity-100 transition-opacity">
                      <button 
                        onClick={(e) => { e.stopPropagation(); handleReview('portal', row.id); }}
                        className="flex-1 bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold py-1.5 rounded-lg text-sm transition-colors"
                      >
                        Automate Application
                      </button>
                      <button 
                        onClick={(e) => e.stopPropagation()}
                        className="p-1.5 bg-slate-800 hover:bg-slate-700 text-slate-300 rounded-lg transition-colors border border-slate-700"
                      >
                        <X size={18} />
                      </button>
                    </div>
                  ) : null}
                </div>
              )
            })}
            {agentApplies?.length === 0 && (
              <div className="col-span-full py-12 text-center border border-dashed border-slate-800 rounded-xl text-slate-500 bg-slate-900/50">
                No portal applications pending execution.
              </div>
            )}
          </div>
        </section>

        {/* Interviews Section */}
        <section>
          <div className="flex items-center gap-2 mb-4">
            <div className="p-2 bg-emerald-500/10 rounded-lg">
              <Mail size={20} className="text-emerald-400" />
            </div>
            <h3 className="text-lg font-semibold text-slate-200">
              {statusFilter === 'PENDING_APPROVAL' ? 'Interview Invitations Pending' : 'Interview Invitations'}
            </h3>
            <span className="ml-2 bg-slate-800 text-slate-300 text-xs py-0.5 px-2.5 rounded-full font-medium">
              {interviews?.length || 0}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {approvalsLoading ? (
               [1].map(i => (
                <div key={i} className="bg-slate-900 border border-slate-800 rounded-xl p-5 h-40 animate-pulse">
                  <div className="h-4 bg-slate-800 rounded w-2/3 mb-4"></div>
                  <div className="h-3 bg-slate-800 rounded w-1/3 mb-2"></div>
                  <div className="h-3 bg-slate-800 rounded w-4/5"></div>
                </div>
              ))
            ) : interviews?.map((row: any, i: number) => {
              const payload = JSON.parse(row.payload);
              return (
                <div 
                  key={i} 
                  className="bg-slate-900 border border-slate-800 rounded-xl p-5 hover:border-emerald-500/50 transition-all group flex flex-col cursor-pointer"
                  onClick={() => handlePreview(row.id, payload.email_subject || 'Interview')}
                >
                  <div className="flex justify-between items-start mb-3">
                    {getStatusBadge(row.status)}
                    <span className="text-xs text-slate-500 font-mono">
                      {row.id.substring(0, 8)}
                    </span>
                  </div>
                  <h4 className="font-semibold text-slate-200 mb-1 break-words">
                    {payload.email_subject || 'Interview Invitation'}
                  </h4>
                  <div className="flex-1 flex flex-col gap-1.5 mb-3">
                    <p className="text-sm text-slate-400 break-words">From: {payload.email_sender || 'Unknown Sender'}</p>
                    {payload.classification?.category && (
                      <span className="text-[11px] font-medium text-emerald-400 bg-emerald-500/10 border border-emerald-500/20 px-2 py-0.5 rounded w-fit">
                        {payload.classification.category}
                      </span>
                    )}
                  </div>
                  
                  <div className="flex gap-2 mt-auto pt-4 border-t border-slate-800/50 opacity-0 group-hover:opacity-100 transition-opacity">
                    {row.status === 'PENDING_APPROVAL' ? (
                      <button 
                        onClick={async (e) => { 
                          e.stopPropagation();
                          try {
                            await axios.post('http://localhost:8000/api/chat/start_review', { approval_id: row.id, type: 'email' });
                          } catch(err) {}
                        }}
                        className="flex-1 bg-slate-800 hover:bg-slate-700 text-slate-200 font-semibold py-1.5 rounded-lg text-sm transition-colors border border-slate-700"
                      >
                        Acknowledge
                      </button>
                    ) : (
                      <div className="flex-1 text-center py-1.5 text-xs text-slate-500 italic">No actions available</div>
                    )}
                  </div>
                </div>
              )
            })}
            {interviews?.length === 0 && (
              <div className="col-span-full py-12 text-center border border-dashed border-slate-800 rounded-xl text-slate-500 bg-slate-900/50">
                No pending interview invitations.
              </div>
            )}
          </div>
        </section>

      </div>

      {/* Preview Modal */}
      <PreviewModal
        isOpen={previewOpen}
        onClose={() => setPreviewOpen(false)}
        title={previewTitle}
        type="approval"
        data={previewData}
        isLoading={previewLoading}
      />

      {/* Screenshot Popup */}
      {screenshotOpen && (
        <div 
          className="fixed inset-0 z-[9999] flex items-center justify-center p-6"
          onClick={() => setScreenshotOpen(false)}
        >
          <div className="absolute inset-0 bg-black/70 backdrop-blur-sm animate-in fade-in duration-200" />
          <div 
            className="relative max-w-4xl max-h-[85vh] w-full bg-[#0f172a] border border-slate-700/80 rounded-2xl shadow-2xl shadow-black/50 flex flex-col animate-in fade-in zoom-in-95 duration-300 overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Header */}
            <div className="flex items-center justify-between px-5 py-3 border-b border-slate-800 bg-slate-900/60 shrink-0">
              <div className="flex items-center gap-2.5">
                <div className="p-1.5 bg-emerald-500/10 rounded-lg">
                  <Camera size={16} className="text-emerald-400" />
                </div>
                <h3 className="text-sm font-semibold text-slate-200 truncate">
                  Screenshot — {screenshotTitle}
                </h3>
              </div>
              <button
                onClick={() => setScreenshotOpen(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-200 hover:bg-slate-800 transition-colors"
              >
                <X size={18} />
              </button>
            </div>
            {/* Image */}
            <div className="flex-1 overflow-auto p-4 flex items-center justify-center bg-slate-950/50">
              <img
                src={screenshotUrl}
                alt="Application proof screenshot"
                className="max-w-full max-h-[70vh] object-contain rounded-lg border border-slate-800"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
