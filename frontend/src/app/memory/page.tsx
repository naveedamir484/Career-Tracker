"use client";

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import axios from 'axios';
import { useState } from 'react';
import { BrainCircuit, Database, MessageSquare, Briefcase, FileCheck, Calendar, X, Activity, Send, Globe } from 'lucide-react';

const ICONS: Record<string, any> = {
  user_preferences: BrainCircuit,
  agentic_automation: Globe,
  approved_responses: FileCheck,
  successful_applications: Briefcase,
  recruiter_conversations: MessageSquare,
  interview_invitations: Calendar,
  center: BrainCircuit
};

const DISPLAY_NAMES: Record<string, string> = {
  user_preferences: "User Instructions",
  agentic_automation: "Web Automation",
  approved_responses: "Approved Responses",
  successful_applications: "Successful Apps",
  recruiter_conversations: "Recruiter Comms",
  interview_invitations: "Interviews"
};

export default function MemoryGraph() {
  const queryClient = useQueryClient();
  const [selectedCollection, setSelectedCollection] = useState<string | null>(null);
  const [newPreference, setNewPreference] = useState('');

  // Fetch settings to get UI Cache TTL
  const { data: settings } = useQuery({
    queryKey: ['settings', 'config'],
    queryFn: async () => {
      const res = await axios.get('http://localhost:8000/api/settings');
      return res.data;
    },
    staleTime: 60000 // Cache settings for 1 minute
  });

  const cacheTtlMs = settings?.cache_ttl ? parseInt(settings.cache_ttl, 10) * 1000 : 60000;

  // Fetch stats for all collections
  const { data: statsData, isLoading: statsLoading } = useQuery({
    queryKey: ['memory', 'stats'],
    queryFn: async () => {
      const res = await axios.get('http://localhost:8000/api/memory');
      return res.data.collections;
    },
    refetchInterval: cacheTtlMs,
    staleTime: cacheTtlMs
  });

  // Fetch detailed items when a node is selected
  const { data: itemsData, isLoading: itemsLoading } = useQuery({
    queryKey: ['memory', 'items', selectedCollection],
    queryFn: async () => {
      if (!selectedCollection) return null;
      const res = await axios.get(`http://localhost:8000/api/memory/${selectedCollection}`);
      return res.data.items;
    },
    enabled: !!selectedCollection,
    staleTime: cacheTtlMs
  });

  const addMemoryItemMutation = useMutation({
    mutationFn: async ({ content, collection }: { content: string, collection: string }) => {
      const res = await axios.post(`http://localhost:8000/api/memory/${collection}`, { content, category: 'general' });
      return res.data;
    },
    onSuccess: (_, variables) => {
      setNewPreference('');
      queryClient.invalidateQueries({ queryKey: ['memory', 'items', variables.collection] });
      queryClient.invalidateQueries({ queryKey: ['memory', 'stats'] });
    }
  });

  // Dynamic Orbital Mathematics
  const calculateOrbit = (index: number, total: number) => {
    // Start from top (-90 degrees)
    const radius = 35; // orbit distance percentage
    const angle = (index / total) * 2 * Math.PI - (Math.PI / 2);
    
    return {
      left: `${50 + radius * Math.cos(angle)}%`,
      top: `${50 + radius * Math.sin(angle)}%`
    };
  };

  const getCount = (name: string) => {
    if (!statsData) return 0;
    const stat = statsData.find((s: any) => s.name === name);
    return stat ? stat.count : 0;
  };

  // Only consider satellite nodes (everything from statsData)
  const totalNodes = statsData ? statsData.length : 0;

  return (
    <div className="animate-in fade-in slide-in-from-bottom-4 duration-500 h-[calc(100vh-8rem)] flex flex-col">
      <div className="mb-4">
        <h2 className="text-3xl font-light tracking-wide text-indigo-400 flex items-center gap-3" style={{ fontFamily: 'Georgia, serif' }}>
          <Database className="text-indigo-500" />
          Semantic Memory
        </h2>
        <p className="text-sm text-slate-400 mt-1">
          Explore the localized vector knowledge base that powers the agent's decision making.
        </p>
      </div>

      <div className="flex-1 flex gap-6 relative">
        
        {/* Graph Container */}
        <div className={`relative flex-1 bg-[#0f172a] border border-slate-800 rounded-xl overflow-hidden shadow-xl shadow-black/40 transition-all duration-500 ${selectedCollection ? 'w-2/3' : 'w-full'}`}>
          
          {/* Background Grid Pattern */}
          <div className="absolute inset-0 opacity-[0.03] pointer-events-none" style={{ backgroundImage: 'radial-gradient(#94a3b8 1px, transparent 1px)', backgroundSize: '32px 32px' }}></div>
          
          {/* SVG Connecting Lines */}
          <svg className="absolute inset-0 w-full h-full pointer-events-none z-0">
            {statsData && statsData.map((stat: any, index: number) => {
              const pos = calculateOrbit(index, totalNodes);
              const isSelected = selectedCollection === stat.name;
              return (
                <line 
                  key={stat.name}
                  x1="50%" 
                  y1="50%" 
                  x2={pos.left} 
                  y2={pos.top} 
                  stroke={isSelected ? "#60a5fa" : "#334155"} 
                  strokeWidth={isSelected ? "3" : "1.5"}
                  strokeDasharray={isSelected ? "none" : "4 4"}
                  className="transition-all duration-1000 ease-in-out"
                />
              );
            })}
          </svg>

          {/* Central Brain Node */}
          <div 
            className="absolute z-10 flex flex-col items-center justify-center transform -translate-x-1/2 -translate-y-1/2 cursor-default"
            style={{ top: '50%', left: '50%' }}
          >
            <div className="w-24 h-24 rounded-full bg-indigo-500/10 border-2 border-indigo-500 flex items-center justify-center shadow-[0_0_30px_-5px_rgba(99,102,241,0.4)] relative">
              <BrainCircuit size={40} className="text-indigo-400 animate-pulse" />
              {/* Orbital dots */}
              <div className="absolute w-full h-full animate-[spin_10s_linear_infinite]">
                <div className="absolute -top-1.5 left-1/2 w-3 h-3 bg-indigo-400 rounded-full shadow-[0_0_10px_rgba(99,102,241,0.8)] -translate-x-1/2"></div>
              </div>
            </div>
            <div className="mt-3 text-sm font-semibold text-slate-200 bg-slate-900/80 px-3 py-1 rounded-full border border-slate-700/50 backdrop-blur-sm">
              Agent Core
            </div>
          </div>

          {/* Satellite Memory Nodes */}
          {statsData && statsData.map((stat: any, index: number) => {
            const pos = calculateOrbit(index, totalNodes);
            const Icon = ICONS[stat.name] || Database;
            const isSelected = selectedCollection === stat.name;
            const hasData = stat.count > 0;

            return (
              <div 
                key={stat.name}
                onClick={() => setSelectedCollection(stat.name)}
                className={`absolute z-10 flex flex-col items-center justify-center transform -translate-x-1/2 -translate-y-1/2 cursor-pointer transition-all duration-1000 ease-in-out hover:scale-110 ${!hasData && !isSelected ? 'opacity-50 hover:opacity-100' : 'opacity-100'}`}
                style={{ top: pos.top, left: pos.left }}
              >
                <div className={`w-16 h-16 rounded-2xl flex items-center justify-center shadow-lg transition-all duration-300 relative ${isSelected ? 'bg-sky-500/20 border-2 border-sky-400 shadow-sky-500/20 scale-110' : 'bg-slate-800 border border-slate-600 hover:border-slate-400'}`}>
                  <Icon size={24} className={isSelected ? 'text-sky-400' : 'text-slate-300'} />
                  
                  {/* Count Badge */}
                  <div className={`absolute -top-2 -right-2 w-6 h-6 rounded-full flex items-center justify-center text-[10px] font-bold border-2 border-[#0f172a] ${hasData ? 'bg-emerald-500 text-emerald-950' : 'bg-slate-700 text-slate-400'}`}>
                    {stat.count}
                  </div>
                </div>
                <div className={`mt-3 text-xs font-medium px-3 py-1 rounded-full border backdrop-blur-sm text-center w-max transition-all duration-300 ${isSelected ? 'text-sky-300 bg-sky-900/30 border-sky-800/50' : 'text-slate-300 bg-slate-900/80 border-slate-700/50'}`}>
                  {DISPLAY_NAMES[stat.name] || stat.name}
                </div>
              </div>
            );
          })}
        </div>

        {/* Data Inspector Panel */}
        {selectedCollection && (
          <div className="w-1/3 bg-[#0f172a] border border-slate-800 rounded-xl overflow-hidden shadow-xl shadow-black/40 flex flex-col animate-in slide-in-from-right-8 duration-300">
            <div className="px-5 py-4 border-b border-slate-800/80 bg-slate-900/80 flex items-center justify-between sticky top-0 z-10 backdrop-blur-md">
              <div className="flex items-center gap-2 text-sky-400">
                {(() => { const Icon = ICONS[selectedCollection] || Database; return <Icon size={18} />; })()}
                <h3 className="font-semibold text-sm uppercase tracking-wider">{DISPLAY_NAMES[selectedCollection] || selectedCollection}</h3>
              </div>
              <button 
                onClick={() => setSelectedCollection(null)}
                className="text-slate-400 hover:text-white bg-slate-800 hover:bg-slate-700 p-1.5 rounded-md transition-colors"
              >
                <X size={16} />
              </button>
            </div>
            
            <div className="flex-1 overflow-y-auto p-5 scrollbar-thin scrollbar-thumb-slate-700 scrollbar-track-transparent">
              <div className="mb-6 bg-sky-950/20 border border-sky-900/30 rounded-lg p-3 flex items-start gap-3">
                <Activity size={16} className="text-sky-400 mt-0.5 shrink-0" />
                <p className="text-xs text-sky-200/70 leading-relaxed">
                  Displaying up to 15 recent vector embeddings from the <strong>{selectedCollection}</strong> ChromaDB collection.
                </p>
              </div>

              {/* Allow manual input for instruction collections */}
              {(selectedCollection === 'user_preferences' || selectedCollection === 'agentic_automation') && (
                <div className="mb-6 flex gap-2">
                  <input 
                    type="text" 
                    value={newPreference}
                    onChange={(e) => setNewPreference(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && newPreference.trim()) {
                        addMemoryItemMutation.mutate({ content: newPreference, collection: selectedCollection });
                      }
                    }}
                    className="flex-1 bg-slate-900 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-200 focus:outline-none focus:ring-2 focus:ring-sky-500/50 placeholder:text-slate-500"
                    placeholder={selectedCollection === 'user_preferences' ? "E.g. Always use a casual tone..." : "E.g. Click 'Easy Apply' first on LinkedIn..."}
                  />
                  <button 
                    onClick={() => {
                      if (newPreference.trim()) addMemoryItemMutation.mutate({ content: newPreference, collection: selectedCollection });
                    }}
                    disabled={addMemoryItemMutation.isPending || !newPreference.trim()}
                    className="bg-sky-500 hover:bg-sky-400 disabled:opacity-50 text-slate-950 p-2 rounded-lg transition-colors flex items-center justify-center shrink-0"
                  >
                    <Send size={18} />
                  </button>
                </div>
              )}

              {itemsLoading ? (
                <div className="space-y-4">
                  {[1,2,3].map(i => (
                    <div key={i} className="animate-pulse bg-slate-800/50 rounded-lg p-4 space-y-3">
                      <div className="h-3 bg-slate-700 rounded w-1/3"></div>
                      <div className="h-2 bg-slate-700 rounded w-full"></div>
                      <div className="h-2 bg-slate-700 rounded w-5/6"></div>
                    </div>
                  ))}
                </div>
              ) : itemsData && itemsData.length > 0 ? (
                <div className="space-y-5">
                  {itemsData.map((item: any, idx: number) => (
                    <div key={item.id} className="bg-slate-900/50 border border-slate-800 rounded-lg overflow-hidden group">
                      <div className="px-3 py-1.5 bg-slate-800/30 border-b border-slate-800 flex justify-between items-center text-[10px] font-mono text-slate-500">
                        <span>ID: {item.id.substring(0, 8)}...</span>
                        <span>Vector</span>
                      </div>
                      <div className="p-4">
                        {item.content && (
                          <div className="text-sm text-slate-300 leading-relaxed mb-4 whitespace-pre-wrap font-sans">
                            {item.content.length > 200 && !selectedCollection.includes('response') 
                              ? item.content.substring(0, 200) + '...' 
                              : item.content}
                          </div>
                        )}
                        
                        {item.metadata && Object.keys(item.metadata).length > 0 && (
                          <div className="bg-[#0b1120] rounded-md p-3 border border-slate-800/80">
                            <h4 className="text-[10px] uppercase font-bold text-slate-500 mb-2 tracking-widest">Metadata</h4>
                            <div className="space-y-1.5 font-mono text-[11px]">
                              {Object.entries(item.metadata).map(([key, value]) => (
                                <div key={key} className="flex">
                                  <span className="text-emerald-400/80 min-w-[80px] shrink-0">"{key}":</span>
                                  <span className="text-amber-200/80 break-all truncate">
                                    {typeof value === 'string' && value.startsWith('{') ? '[JSON Object]' : String(value)}
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-center py-12 px-4">
                  <Database size={48} className="text-slate-700 mx-auto mb-4" />
                  <p className="text-slate-400 text-sm">No memory vectors found in this collection.</p>
                </div>
              )}
            </div>
          </div>
        )}

      </div>
    </div>
  );
}
