import { useState, useEffect, useRef } from 'react';
import { Settings, Volume2, Power, Layers, Zap, Speaker, Activity, Clock, Sliders, ChevronDown, Info, Edit2, Check, ExternalLink, Cpu, Shield } from 'lucide-react';

type OutputDevice = { id: string; name: string };

function App() {
  const [activeTab, setActiveTab] = useState<'2dev' | '3dev' | 'about'>(() => {
    return (localStorage.getItem('activeTab') as '2dev' | '3dev' | 'about') || '2dev';
  });
  const [masterVolume, setMasterVolume] = useState(() => parseInt(localStorage.getItem('masterVolume') || '80'));
  const [volFL, setVolFL] = useState(() => parseInt(localStorage.getItem('volFL') || '100'));
  const [volFR, setVolFR] = useState(() => parseInt(localStorage.getItem('volFR') || '100'));
  const [volC, setVolC] = useState(() => parseInt(localStorage.getItem('volC') || '100'));
  const [volLFE, setVolLFE] = useState(() => parseInt(localStorage.getItem('volLFE') || '100'));
  const [volRL, setVolRL] = useState(() => parseInt(localStorage.getItem('volRL') || '100'));
  const [volRR, setVolRR] = useState(() => parseInt(localStorage.getItem('volRR') || '100'));
  const [crossoverEnabled, setCrossoverEnabled] = useState(() => {
    return localStorage.getItem('crossoverEnabled') === 'true';
  });
  const [crossoverFrequency] = useState(() => {
    return parseInt(localStorage.getItem('crossoverFrequency') || '80');
  });
  const [frontDelay, setFrontDelay] = useState(() => parseInt(localStorage.getItem('frontDelay') || '0'));
  const [centerDelay, setCenterDelay] = useState(() => parseInt(localStorage.getItem('centerDelay') || '0'));
  const [rearDelay, setRearDelay] = useState(() => {
    const saved = localStorage.getItem('rearDelay');
    if (saved === '12' || saved === null) {
      localStorage.setItem('rearDelay', '0');
      return 0;
    }
    return parseInt(saved);
  });
  const [upmixMode, setUpmixMode] = useState(() => localStorage.getItem('upmixMode') || 'mirror');
  const [outputs, setOutputs] = useState<OutputDevice[]>([]);
  const [inputs, setInputs] = useState<OutputDevice[]>([]);
  const [inputDevice, setInputDevice] = useState<string>("");
  const [frontDevice, setFrontDevice] = useState<string>("");
  const [centerDevice, setCenterDevice] = useState<string>("");
  const [rearDevice, setRearDevice] = useState<string>("");
  const [audioFormat, setAudioFormat] = useState("Waiting for stream...");
  const [numChannels, setNumChannels] = useState(8);
  const [routingActive, setRoutingActive] = useState(false);
  const [isStartingUp, setIsStartingUp] = useState(true);
  const [peaks, setPeaks] = useState<number[]>([0,0,0,0,0,0,0,0]);
  const [syncTestPlaying, setSyncTestPlaying] = useState(false);
  const [devGithub, setDevGithub] = useState(() => localStorage.getItem('devGithub') || 'abhinav2231');
  const [devInstagram, setDevInstagram] = useState(() => {
    const val = localStorage.getItem('devInstagram');
    return (val === 'abhinav_2231' || !val) ? 'ig_abhi.nav' : val;
  });
  const [devLinkedIn, setDevLinkedIn] = useState(() => {
    const val = localStorage.getItem('devLinkedIn');
    return (val === 'abhinav-puthukkudi' || !val) ? 'abhinav_2231' : val;
  });

  const [isEditingGithub, setIsEditingGithub] = useState(false);
  const [isEditingInstagram, setIsEditingInstagram] = useState(false);
  const [isEditingLinkedIn, setIsEditingLinkedIn] = useState(false);

  useEffect(() => {
    localStorage.setItem('devGithub', devGithub);
    localStorage.setItem('devInstagram', devInstagram);
    localStorage.setItem('devLinkedIn', devLinkedIn);
  }, [devGithub, devInstagram, devLinkedIn]);

  const ws = useRef<WebSocket | null>(null);
  const pendingUpdates = useRef<any>(null);
  const throttleTimer = useRef<any>(null);

  // Save settings to localStorage whenever they change
  useEffect(() => {
    localStorage.setItem('activeTab', activeTab);
    localStorage.setItem('masterVolume', masterVolume.toString());
    localStorage.setItem('volFL', volFL.toString());
    localStorage.setItem('volFR', volFR.toString());
    localStorage.setItem('volC', volC.toString());
    localStorage.setItem('volLFE', volLFE.toString());
    localStorage.setItem('volRL', volRL.toString());
    localStorage.setItem('volRR', volRR.toString());
    localStorage.setItem('frontDelay', frontDelay.toString());
    localStorage.setItem('centerDelay', centerDelay.toString());
    localStorage.setItem('rearDelay', rearDelay.toString());
    localStorage.setItem('upmixMode', upmixMode);
    localStorage.setItem('crossoverEnabled', crossoverEnabled.toString());
    localStorage.setItem('crossoverFrequency', crossoverFrequency.toString());
  }, [activeTab, masterVolume, volFL, volFR, volC, volLFE, volRL, volRR, frontDelay, centerDelay, rearDelay, upmixMode, crossoverEnabled, crossoverFrequency]);

  useEffect(() => {
    if (inputDevice) localStorage.setItem('inputDevice', inputDevice);
    if (frontDevice) localStorage.setItem('frontDevice', frontDevice);
    if (centerDevice) localStorage.setItem('centerDevice', centerDevice);
    if (rearDevice) localStorage.setItem('rearDevice', rearDevice);
  }, [inputDevice, frontDevice, centerDevice, rearDevice]);

  useEffect(() => {
    // Simulate startup animation delay
    setTimeout(() => setIsStartingUp(false), 2000);
    
    let reconnectTimer: any;
    
    const connectWS = () => {
      console.log("Connecting to DSP Backend WebSocket...");
      const socket = new WebSocket('ws://localhost:8080');
      ws.current = socket;
      
      socket.onopen = () => {
        console.log("WebSocket Connected successfully!");
        socket.send(JSON.stringify({
          type: 'UPDATE_VOLUME',
          volFL, volFR, volC, volLFE, volRL, volRR,
          masterVolume, frontDelay, centerDelay, rearDelay,
          frontDevice, centerDevice, rearDevice, inputDevice, upmixMode,
          crossoverEnabled, crossoverFrequency
        }));
      };
      
      socket.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === 'DEVICES') {
          setOutputs(data.outputs);
          setInputs(data.inputs);
          const savedFront = localStorage.getItem('frontDevice');
          const savedCenter = localStorage.getItem('centerDevice');
          const savedRear = localStorage.getItem('rearDevice');
          const savedInput = localStorage.getItem('inputDevice');

          if (data.outputs.length > 0) {
             if (savedFront && data.outputs.find((o: OutputDevice) => o.id === savedFront)) {
                 setFrontDevice(savedFront);
             } else {
                 setFrontDevice(data.outputs[0].id);
             }
             if (savedCenter && data.outputs.find((o: OutputDevice) => o.id === savedCenter)) {
                 setCenterDevice(savedCenter);
             } else if (data.outputs.length > 2) {
                 setCenterDevice(data.outputs[2].id);
             } else {
                 setCenterDevice(data.outputs[0].id);
             }
             if (savedRear && data.outputs.find((o: OutputDevice) => o.id === savedRear)) {
                 setRearDevice(savedRear);
             } else if (data.outputs.length > 1) {
                 setRearDevice(data.outputs[1].id);
             } else {
                 setRearDevice(data.outputs[0].id);
             }
          }
          if (data.inputs.length > 0) {
             if (savedInput && data.inputs.find((i: OutputDevice) => i.id === savedInput)) {
                 setInputDevice(savedInput);
             } else {
                 const nahimic = data.inputs.find((i: OutputDevice) => i.name.toLowerCase().includes("nahimic"));
                 const vbCable = data.inputs.find((i: OutputDevice) => i.name.toLowerCase().includes("virtual") || i.name.toLowerCase().includes("cable"));
                 const loopback = data.inputs.find((i: OutputDevice) => i.name.includes("[Loopback]"));
                 setInputDevice(nahimic ? nahimic.id : (vbCable ? vbCable.id : (loopback ? loopback.id : data.inputs[0].id)));
             }
          }
        } else if (data.type === 'AUDIO_FORMAT') {
          setAudioFormat(data.format);
          if (data.channels !== undefined) {
            setNumChannels(data.channels);
          }
        } else if (data.type === 'PEAKS') {
          setPeaks(data.peaks);
        }
      };
      
      socket.onclose = () => {
        console.warn("WebSocket disconnected. Attempting to reconnect in 2 seconds...");
        setRoutingActive(false);
        setSyncTestPlaying(false);
        reconnectTimer = setTimeout(connectWS, 2000);
      };
      
      socket.onerror = (err) => {
        console.error("WebSocket error:", err);
        socket.close();
      };
    };
    
    connectWS();
    
    return () => {
      clearTimeout(reconnectTimer);
      ws.current?.close();
    };
  }, []);

  useEffect(() => {
    pendingUpdates.current = {
      volFL, volFR, volC, volLFE, volRL, volRR,
      masterVolume,
      frontDelay,
      centerDelay,
      rearDelay,
      frontDevice,
      centerDevice,
      rearDevice,
      inputDevice,
      upmixMode,
      crossoverEnabled,
      crossoverFrequency
    };

    if (!throttleTimer.current) {
      if (ws.current?.readyState === WebSocket.OPEN) {
        ws.current.send(JSON.stringify({
          type: 'UPDATE_VOLUME',
          ...pendingUpdates.current
        }));
        pendingUpdates.current = null;
      }
      
      throttleTimer.current = setTimeout(() => {
        throttleTimer.current = null;
        if (pendingUpdates.current && ws.current?.readyState === WebSocket.OPEN) {
          ws.current.send(JSON.stringify({
            type: 'UPDATE_VOLUME',
            ...pendingUpdates.current
          }));
          pendingUpdates.current = null;
        }
      }, 50);
    }
  }, [volFL, volFR, volC, volLFE, volRL, volRR, masterVolume, frontDelay, centerDelay, rearDelay, frontDevice, centerDevice, rearDevice, inputDevice, upmixMode, crossoverEnabled, crossoverFrequency]);


  const testSpeaker = (channel: string, isFront: boolean) => {
     if (ws.current?.readyState === WebSocket.OPEN) {
        let device = frontDevice;
        if (activeTab === '3dev') {
           if (channel === 'C') device = centerDevice;
           else if (channel === 'RL' || channel === 'RR') device = rearDevice;
        } else {
           device = isFront ? frontDevice : rearDevice;
        }
        ws.current.send(JSON.stringify({
           type: 'TEST_TONE',
           device: device,
           channel: channel
        }));
     }
  };


  const toggleRouting = () => {
     if (!ws.current || ws.current.readyState !== WebSocket.OPEN) return;
     
     if (routingActive) {
        ws.current.send(JSON.stringify({ type: 'STOP_ROUTING' }));
        setRoutingActive(false);
        setSyncTestPlaying(false);
     } else {
        if (activeTab === '3dev') {
           if (!inputDevice || !frontDevice || !rearDevice || !centerDevice) {
              console.error("Devices not selected properly!");
              return;
           }
           ws.current.send(JSON.stringify({ 
              type: 'START_ROUTING',
              input_device: inputDevice,
              front_device: frontDevice,
              rear_device: rearDevice,
              center_device: centerDevice,
              mode: '3-device'
           }));
        } else {
           if (!inputDevice || !frontDevice || !rearDevice) {
              console.error("Devices not selected properly!");
              return;
           }
           ws.current.send(JSON.stringify({ 
              type: 'START_ROUTING',
              input_device: inputDevice,
              front_device: frontDevice,
              rear_device: rearDevice,
              mode: '2-device'
           }));
        }
        setRoutingActive(true);
     }
  };

  const toggleSyncTest = () => {
     if (!ws.current || ws.current.readyState !== WebSocket.OPEN) return;
     
     if (syncTestPlaying) {
        ws.current.send(JSON.stringify({ type: 'STOP_SYNC_TEST' }));
        setSyncTestPlaying(false);
     } else {
        if (!routingActive) {
           if (activeTab === '3dev') {
              if (!inputDevice || !frontDevice || !rearDevice || !centerDevice) {
                 console.error("Devices not selected properly!");
                 return;
              }
              ws.current.send(JSON.stringify({ 
                 type: 'START_ROUTING',
                 input_device: inputDevice,
                 front_device: frontDevice,
                 rear_device: rearDevice,
                 center_device: centerDevice,
                 mode: '3-device'
              }));
           } else {
              if (!inputDevice || !frontDevice || !rearDevice) {
                 console.error("Devices not selected properly!");
                 return;
              }
              ws.current.send(JSON.stringify({ 
                 type: 'START_ROUTING',
                 input_device: inputDevice,
                 front_device: frontDevice,
                 rear_device: rearDevice,
                 mode: '2-device'
              }));
           }
           setRoutingActive(true);
        }
        ws.current.send(JSON.stringify({ type: 'START_SYNC_TEST' }));
        setSyncTestPlaying(true);
     }
  };

  const handleTabChange = (tab: '2dev' | '3dev' | 'about') => {
    if (tab === activeTab) return;
    // Only stop routing if switching between different device configurations
    if (routingActive && tab !== 'about' && activeTab !== 'about') {
      if (ws.current?.readyState === WebSocket.OPEN) {
         ws.current.send(JSON.stringify({ type: 'STOP_ROUTING' }));
      }
      setRoutingActive(false);
      setSyncTestPlaying(false);
    }
    setActiveTab(tab);
  };

  return (
    <div className="min-h-screen flex flex-col p-6 pt-10 text-[#e2e8f0] font-sans overflow-y-auto">
      {/* Invisible Drag Region for Custom Titlebar */}
      <div className="fixed top-0 left-0 right-0 h-8 z-[9999]" style={{ WebkitAppRegion: 'drag' } as React.CSSProperties}></div>

      {/* Startup Animation Overlay */}
      {isStartingUp && (
        <div className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#0f172a] transition-opacity duration-1000">
          <div className="relative flex items-center justify-center mb-8">
            <div className="absolute w-32 h-32 rounded-full border-t-2 border-[#00f0ff] animate-spin"></div>
            <div className="absolute w-24 h-24 rounded-full border-b-2 border-indigo-500 animate-spin" style={{ animationDirection: 'reverse', animationDuration: '1.5s' }}></div>
            <Layers className="w-12 h-12 text-[#00f0ff] animate-pulse" />
          </div>
          <h1 className="text-3xl font-bold tracking-widest text-transparent bg-clip-text bg-gradient-to-r from-[#00f0ff] to-indigo-400">
            EASY SURROUND
          </h1>
          <p className="text-indigo-300/60 mt-2 tracking-widest text-sm uppercase">Initializing DSP Engine...</p>
        </div>
      )}

      {/* Header */}
      <header className="relative flex items-center justify-between mb-8 p-6 rounded-2xl bg-gradient-to-r from-slate-900/80 via-slate-800/80 to-slate-900/80 backdrop-blur-xl border border-white/10 shadow-[0_4px_20px_rgba(0,0,0,0.5)] overflow-hidden animate-fade-in-up">
        {/* Stylish glowing line at the top */}
        <div className="absolute top-0 left-0 right-0 h-[2px] bg-gradient-to-r from-transparent via-[#00f0ff] to-transparent opacity-70"></div>
        <div className="flex items-center gap-3 relative z-10">
          <Layers className="w-8 h-8 text-[#00f0ff] drop-shadow-[0_0_10px_rgba(0,240,255,0.8)]" />
          <h1 className="text-2xl font-bold tracking-wider text-white">
            EASY SURROUND <span className="text-sm font-normal text-[#00f0ff] bg-white/10 px-2 py-1 rounded ml-2 backdrop-blur-md border border-white/10">PRO</span>
          </h1>
        </div>



        <div className="flex items-center gap-6">
          <div className="flex items-center gap-2">
            <Activity className={`w-4 h-4 ${routingActive ? 'text-[#00f0ff] drop-shadow-[0_0_5px_rgba(0,240,255,1)] animate-pulse' : 'text-slate-500'}`} />
            <span className={`text-sm ${routingActive ? 'text-[#00f0ff]' : 'text-slate-400'}`}>{routingActive ? 'DSP Engine Active' : 'DSP Engine Stopped'}</span>
          </div>
          <button 
            onClick={toggleRouting}
            className={`w-12 h-12 rounded-full flex items-center justify-center transition-all duration-300 cursor-pointer ${routingActive ? 'bg-[#00f0ff] text-slate-900 shadow-[0_0_20px_rgba(0,240,255,0.8)] scale-105' : 'glass-panel text-slate-400 hover:text-white hover:scale-105'}`}
          >
            <Power className="w-6 h-6" />
          </button>
        </div>
      </header>

      {/* Page Tabs */}
      <div className={`flex gap-4 mb-6 transition-opacity duration-1000 ${isStartingUp ? 'opacity-0' : 'opacity-100'}`}>
        <button
          onClick={() => handleTabChange('2dev')}
          className={`flex items-center gap-2 px-5 py-3 rounded-xl font-medium transition-all duration-300 cursor-pointer border ${
            activeTab === '2dev'
              ? 'bg-[#00f0ff]/10 text-[#00f0ff] border-[#00f0ff]/50 shadow-[0_0_15px_rgba(0,240,255,0.25)]'
              : 'bg-slate-900/40 text-slate-400 border-white/10 hover:text-white hover:bg-slate-800/40'
          }`}
        >
          <Sliders className="w-4 h-4" /> Dual-Device Output
        </button>
        <button
          onClick={() => handleTabChange('3dev')}
          className={`flex items-center gap-2 px-5 py-3 rounded-xl font-medium transition-all duration-300 cursor-pointer border ${
            activeTab === '3dev'
              ? 'bg-[#00f0ff]/10 text-[#00f0ff] border-[#00f0ff]/50 shadow-[0_0_15px_rgba(0,240,255,0.25)]'
              : 'bg-slate-900/40 text-slate-400 border-white/10 hover:text-white hover:bg-slate-800/40'
          }`}
        >
          <Layers className="w-4 h-4" /> Three-Device Output
        </button>
        <button
          onClick={() => handleTabChange('about')}
          className={`flex items-center gap-2 px-5 py-3 rounded-xl font-medium transition-all duration-300 cursor-pointer border ${
            activeTab === 'about'
              ? 'bg-[#00f0ff]/10 text-[#00f0ff] border-[#00f0ff]/50 shadow-[0_0_15px_rgba(0,240,255,0.25)]'
              : 'bg-slate-900/40 text-slate-400 border-white/10 hover:text-white hover:bg-slate-800/40'
          }`}
        >
          <Info className="w-4 h-4" /> About & Developer
        </button>
      </div>

      {activeTab === 'about' ? (
        <main className={`flex-1 grid grid-cols-1 lg:grid-cols-3 gap-6 transition-opacity duration-1000 ${isStartingUp ? 'opacity-0' : 'opacity-100'} animate-fade-in-up`}>
          {/* Card 1: Developer Profile */}
          <div className="glass-panel rounded-2xl p-6 flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-6 pb-4 border-b border-white/10">
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <Cpu className="w-5 h-5 text-[#00f0ff]" /> Developer Profile
                </h2>
                <span className="text-xs text-[#00f0ff] bg-[#00f0ff]/10 px-2 py-1 rounded border border-[#00f0ff]/20">Author</span>
              </div>

              <div className="flex flex-col items-center mb-8">
                <div className="relative w-24 h-24 rounded-full bg-gradient-to-tr from-indigo-500 to-[#00f0ff] p-0.5 shadow-[0_0_20px_rgba(0,240,255,0.3)] mb-4">
                  <div className="w-full h-full rounded-full bg-slate-950 flex items-center justify-center text-3xl font-bold text-white tracking-wider font-sans">
                    A
                  </div>
                </div>
                <h3 className="text-xl font-bold text-white mb-1">Abhinav</h3>
                <p className="text-xs text-indigo-300 uppercase tracking-widest font-semibold">Creator & Lead Architect</p>
                <p className="text-sm text-slate-400 text-center mt-4 px-4 leading-relaxed">
                  Audio systems developer passionate about building high-performance, real-time DSP routing applications for Windows.
                </p>
              </div>

              <div className="space-y-4 pt-6 border-t border-white/10">
                <h4 className="text-xs uppercase tracking-widest text-indigo-300 font-bold mb-3">Connect / Social IDs</h4>
                
                {/* GitHub */}
                <div className="flex items-center justify-between p-3 rounded-xl bg-black/20 border border-white/5 group hover:border-[#00f0ff]/30 transition-all">
                  <div className="flex items-center gap-3">
                    <svg className="w-5 h-5 text-slate-400 group-hover:text-white transition-colors" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <path d="M9 19c-5 1.5-5-2.5-7-3m14 6v-3.87a3.37 3.37 0 0 0-.94-2.61c3.14-.35 6.44-1.54 6.44-7A5.44 5.44 0 0 0 20 4.77 5.07 5.07 0 0 0 19.91 1S18.73.65 16 2.48a13.38 13.38 0 0 0-7 0C6.27.65 5.09 1 5.09 1A5.07 5.07 0 0 0 5 4.77a5.44 5.44 0 0 0-1.5 3.78c0 5.42 3.3 6.61 6.44 7A3.37 3.37 0 0 0 9 18.13V22"></path>
                    </svg>
                    <div className="flex flex-col">
                      <span className="text-xs text-slate-500">GitHub</span>
                      {isEditingGithub ? (
                        <input
                          type="text"
                          value={devGithub}
                          onChange={(e) => setDevGithub(e.target.value)}
                          onKeyDown={(e) => e.key === 'Enter' && setIsEditingGithub(false)}
                          className="bg-slate-900 border border-[#00f0ff]/50 rounded px-1.5 py-0.5 text-sm text-white focus:outline-none focus:ring-1 focus:ring-[#00f0ff]/50 w-36"
                          autoFocus
                        />
                      ) : (
                        <a 
                          href={`https://github.com/${devGithub}`} 
                          target="_blank" 
                          rel="noreferrer"
                          className="text-sm font-semibold text-slate-200 hover:text-[#00f0ff] transition-colors flex items-center gap-1"
                        >
                          {devGithub} <ExternalLink className="w-3 h-3 opacity-50" />
                        </a>
                      )}
                    </div>
                  </div>
                  <button 
                    onClick={() => setIsEditingGithub(!isEditingGithub)} 
                    className="p-2 hover:bg-white/10 rounded-lg text-slate-400 hover:text-white transition-colors cursor-pointer"
                  >
                    {isEditingGithub ? <Check className="w-4 h-4 text-green-400" /> : <Edit2 className="w-4 h-4" />}
                  </button>
                </div>

                {/* Instagram */}
                <div className="flex items-center justify-between p-3 rounded-xl bg-black/20 border border-white/5 group hover:border-[#00f0ff]/30 transition-all">
                  <div className="flex items-center gap-3">
                    <svg className="w-5 h-5 text-slate-400 group-hover:text-white transition-colors" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <rect x="2" y="2" width="20" height="20" rx="5" ry="5"></rect>
                      <path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z"></path>
                      <line x1="17.5" y1="6.5" x2="17.51" y2="6.5"></line>
                    </svg>
                    <div className="flex flex-col">
                      <span className="text-xs text-slate-500">Instagram</span>
                      {isEditingInstagram ? (
                        <input
                          type="text"
                          value={devInstagram}
                          onChange={(e) => setDevInstagram(e.target.value)}
                          onKeyDown={(e) => e.key === 'Enter' && setIsEditingInstagram(false)}
                          className="bg-slate-900 border border-[#00f0ff]/50 rounded px-1.5 py-0.5 text-sm text-white focus:outline-none focus:ring-1 focus:ring-[#00f0ff]/50 w-36"
                          autoFocus
                        />
                      ) : (
                        <a 
                          href={`https://instagram.com/${devInstagram}`} 
                          target="_blank" 
                          rel="noreferrer"
                          className="text-sm font-semibold text-slate-200 hover:text-[#00f0ff] transition-colors flex items-center gap-1"
                        >
                          @{devInstagram} <ExternalLink className="w-3 h-3 opacity-50" />
                        </a>
                      )}
                    </div>
                  </div>
                  <button 
                    onClick={() => setIsEditingInstagram(!isEditingInstagram)} 
                    className="p-2 hover:bg-white/10 rounded-lg text-slate-400 hover:text-white transition-colors cursor-pointer"
                  >
                    {isEditingInstagram ? <Check className="w-4 h-4 text-green-400" /> : <Edit2 className="w-4 h-4" />}
                  </button>
                </div>

                {/* LinkedIn */}
                <div className="flex items-center justify-between p-3 rounded-xl bg-black/20 border border-white/5 group hover:border-[#00f0ff]/30 transition-all">
                  <div className="flex items-center gap-3">
                    <svg className="w-5 h-5 text-slate-400 group-hover:text-white transition-colors" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                      <path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4v-7a6 6 0 0 1 6-6z"></path>
                      <rect x="2" y="9" width="4" height="12"></rect>
                      <circle cx="4" cy="4" r="2"></circle>
                    </svg>
                    <div className="flex flex-col">
                      <span className="text-xs text-slate-500">LinkedIn</span>
                      {isEditingLinkedIn ? (
                        <input
                          type="text"
                          value={devLinkedIn}
                          onChange={(e) => setDevLinkedIn(e.target.value)}
                          onKeyDown={(e) => e.key === 'Enter' && setIsEditingLinkedIn(false)}
                          className="bg-slate-900 border border-[#00f0ff]/50 rounded px-1.5 py-0.5 text-sm text-white focus:outline-none focus:ring-1 focus:ring-[#00f0ff]/50 w-36"
                          autoFocus
                        />
                      ) : (
                        <a 
                          href={`https://linkedin.com/in/${devLinkedIn}`} 
                          target="_blank" 
                          rel="noreferrer"
                          className="text-sm font-semibold text-slate-200 hover:text-[#00f0ff] transition-colors flex items-center gap-1"
                        >
                          {devLinkedIn} <ExternalLink className="w-3 h-3 opacity-50" />
                        </a>
                      )}
                    </div>
                  </div>
                  <button 
                    onClick={() => setIsEditingLinkedIn(!isEditingLinkedIn)} 
                    className="p-2 hover:bg-white/10 rounded-lg text-slate-400 hover:text-white transition-colors cursor-pointer"
                  >
                    {isEditingLinkedIn ? <Check className="w-4 h-4 text-green-400" /> : <Edit2 className="w-4 h-4" />}
                  </button>
                </div>

              </div>
            </div>
            
            <div className="text-xs text-slate-500 text-center pt-6 border-t border-white/5">
              Profile details are persisted locally on your device.
            </div>
          </div>

          {/* Card 2: Features Details */}
          <div className="glass-panel rounded-2xl p-6 lg:col-span-2 flex flex-col justify-between">
            <div>
              <div className="flex items-center justify-between mb-6 pb-4 border-b border-white/10">
                <h2 className="text-lg font-semibold text-white flex items-center gap-2">
                  <Shield className="w-5 h-5 text-[#00f0ff]" /> Engine Features & Architecture
                </h2>
                <span className="text-xs text-indigo-300 bg-indigo-500/10 px-2.5 py-1 rounded border border-indigo-500/20 font-semibold uppercase tracking-wider">v1.1.0</span>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                
                {/* Feature 1 */}
                <div className="p-4 rounded-xl bg-black/10 border border-white/5 flex flex-col gap-2">
                  <div className="flex items-center gap-2">
                    <div className="w-2 h-2 rounded-full bg-[#00f0ff]"></div>
                    <h4 className="text-sm font-bold text-white">Multi-Device Audio Splitting</h4>
                  </div>
                  <p className="text-xs text-slate-400 leading-relaxed">
                    Decodes 5.1 and 7.1 surround sound audio channels and routes them across completely independent physical hardware adapters (onboard ports, USB cards, AUX connections) in real time.
                  </p>
                </div>

                {/* Feature 2 */}
                <div className="p-4 rounded-xl bg-black/10 border border-white/5 flex flex-col gap-2">
                  <div className="flex items-center gap-2">
                    <div className="w-2 h-2 rounded-full bg-[#00f0ff]"></div>
                    <h4 className="text-sm font-bold text-white">Sub-Millisecond WASAPI Loopback</h4>
                  </div>
                  <p className="text-xs text-slate-400 leading-relaxed">
                    Utilizes exclusive loopback stream capture interfaces through native WASAPI audio sessions, minimizing DSP processing buffers for delay-free performance.
                  </p>
                </div>

                {/* Feature 3 */}
                <div className="p-4 rounded-xl bg-black/10 border border-white/5 flex flex-col gap-2">
                  <div className="flex items-center gap-2">
                    <div className="w-2 h-2 rounded-full bg-[#00f0ff]"></div>
                    <h4 className="text-sm font-bold text-white">Bass Management & Active Crossover</h4>
                  </div>
                  <p className="text-xs text-slate-400 leading-relaxed">
                    Applies custom active Linkwitz-Riley crossover filters. Routes low frequency bounds below the crossover point (LPF) straight into the subwoofer channel while keeping high signals on satellites (HPF).
                  </p>
                </div>

                {/* Feature 4 */}
                <div className="p-4 rounded-xl bg-black/10 border border-white/5 flex flex-col gap-2">
                  <div className="flex items-center gap-2">
                    <div className="w-2 h-2 rounded-full bg-[#00f0ff]"></div>
                    <h4 className="text-sm font-bold text-white">Hardware Volume Sync & Mirroring</h4>
                  </div>
                  <p className="text-xs text-slate-400 leading-relaxed">
                    Tracks global Windows media keystrokes and endpoint changes, instantly calculating and mirroring relative gain coefficients to each connected card directly in their WASAPI sessions.
                  </p>
                </div>

                {/* Feature 5 */}
                <div className="p-4 rounded-xl bg-black/10 border border-white/5 flex flex-col gap-2">
                  <div className="flex items-center gap-2">
                    <div className="w-2 h-2 rounded-full bg-[#00f0ff]"></div>
                    <h4 className="text-sm font-bold text-white">Millisecond Sync Delay Alignment</h4>
                  </div>
                  <p className="text-xs text-slate-400 leading-relaxed">
                    Provides individual software delay line buffers up to 100ms per audio channel. Synchronizes slower USB sound adapters and Bluetooth paths with direct low-latency analog endpoints.
                  </p>
                </div>

                {/* Feature 6 */}
                <div className="p-4 rounded-xl bg-black/10 border border-white/5 flex flex-col gap-2">
                  <div className="flex items-center gap-2">
                    <div className="w-2 h-2 rounded-full bg-[#00f0ff]"></div>
                    <h4 className="text-sm font-bold text-white">Dynamic Stereo Upmix Modes</h4>
                  </div>
                  <p className="text-xs text-slate-400 leading-relaxed">
                    Features advanced stereo matrix upmixing to extract ambient signals for rear outputs, alongside mirror mode duplication and surround channel configuration checks.
                  </p>
                </div>

              </div>

              {/* Read-only system status bar */}
              <div className="mt-6 p-4 rounded-xl bg-slate-900/60 border border-white/10 flex flex-wrap gap-6 items-center justify-between">
                <div className="flex items-center gap-2">
                  <Activity className={`w-4 h-4 ${routingActive ? 'text-[#00f0ff] animate-pulse' : 'text-slate-500'}`} />
                  <span className="text-xs text-slate-400 font-semibold uppercase tracking-wider">DSP Status:</span>
                  <span className={`text-xs font-bold ${routingActive ? 'text-[#00f0ff]' : 'text-slate-400'}`}>
                    {routingActive ? 'Active & Routing' : 'Engine Stopped'}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <Zap className="w-4 h-4 text-indigo-400" />
                  <span className="text-xs text-slate-400 font-semibold uppercase tracking-wider">Format:</span>
                  <span className="text-xs font-bold text-slate-200">{audioFormat}</span>
                </div>
                <div className="flex items-center gap-2">
                  <Layers className="w-4 h-4 text-[#00f0ff]" />
                  <span className="text-xs text-slate-400 font-semibold uppercase tracking-wider">Active Channels:</span>
                  <span className="text-xs font-bold text-slate-200">{numChannels} Ch</span>
                </div>
              </div>
            </div>

            <div className="text-xs text-slate-500 pt-6 border-t border-white/5 flex items-center justify-between mt-6">
              <span>EasySurround Engine &bull; Developed by Abhinav</span>
              <span>Open Source under MIT License</span>
            </div>
          </div>
        </main>
      ) : (
        <main className={`flex-1 grid grid-cols-1 lg:grid-cols-3 gap-6 transition-opacity duration-1000 ${isStartingUp ? 'opacity-0' : 'opacity-100'}`}>
        
        {/* Left Column: Output Selection & Master */}
        <div className="flex flex-col gap-6">
          <div className="glass-panel rounded-2xl p-6 animate-fade-in-up delay-100">
            <h2 className="text-lg font-semibold text-white mb-6 flex items-center gap-2">
              <Volume2 className="w-5 h-5 text-[#00f0ff]"/> Master Control
            </h2>
            
            <div className="mb-6">
              <div className="flex justify-between text-sm mb-3">
                <span className="text-slate-300 font-medium">Master Volume</span>
                <span className="text-[#00f0ff] font-bold drop-shadow-[0_0_5px_rgba(0,240,255,0.5)]">{masterVolume}%</span>
              </div>
              <input 
                type="range" min="0" max="100" value={masterVolume} 
                className="w-full cursor-pointer"
                onChange={(e) => setMasterVolume(parseInt(e.target.value))}
              />
            </div>

            <div className="space-y-5 pt-6 border-t border-white/10">
              <div>
                <label className="text-xs uppercase tracking-widest text-indigo-300 mb-2 block font-semibold">Capture Input</label>
                <div className="relative">
                  <select value={inputDevice} onChange={(e) => setInputDevice(e.target.value)} className="w-full bg-black/20 border border-white/10 rounded-xl p-3.5 text-sm appearance-none outline-none focus:border-[#00f0ff] focus:ring-1 focus:ring-[#00f0ff]/50 transition-all cursor-pointer hover:bg-black/30">
                    {inputs.map(i => <option key={`in-${i.id}`} value={i.id} className="bg-slate-900">{i.name}</option>)}
                  </select>
                  <ChevronDown className="w-4 h-4 absolute right-4 top-4 text-[#00f0ff] pointer-events-none" />
                </div>
              </div>
              <div>
                <label className="text-xs uppercase tracking-widest text-indigo-300 mb-2 block font-semibold">
                  {activeTab === '3dev' ? 'Front Output (FL/FR/Sub)' : 'Front Output'}
                </label>
                <div className="relative">
                  <select value={frontDevice} onChange={(e) => setFrontDevice(e.target.value)} className="w-full bg-black/20 border border-white/10 rounded-xl p-3.5 text-sm appearance-none outline-none focus:border-[#00f0ff] focus:ring-1 focus:ring-[#00f0ff]/50 transition-all cursor-pointer hover:bg-black/30">
                    {outputs.map(o => <option key={`front-${o.id}`} value={o.id} className="bg-slate-900">{o.name}</option>)}
                  </select>
                  <ChevronDown className="w-4 h-4 absolute right-4 top-4 text-slate-400 pointer-events-none" />
                </div>
              </div>
              {activeTab === '3dev' && (
                <div>
                  <label className="text-xs uppercase tracking-widest text-indigo-300 mb-2 block font-semibold">Center Output</label>
                  <div className="relative">
                    <select value={centerDevice} onChange={(e) => setCenterDevice(e.target.value)} className="w-full bg-black/20 border border-white/10 rounded-xl p-3.5 text-sm appearance-none outline-none focus:border-[#00f0ff] focus:ring-1 focus:ring-[#00f0ff]/50 transition-all cursor-pointer hover:bg-black/30">
                      {outputs.map(o => <option key={`center-${o.id}`} value={o.id} className="bg-slate-900">{o.name}</option>)}
                    </select>
                    <ChevronDown className="w-4 h-4 absolute right-4 top-4 text-slate-400 pointer-events-none" />
                  </div>
                </div>
              )}
              <div>
                <label className="text-xs uppercase tracking-widest text-indigo-300 mb-2 block font-semibold">Rear Output</label>
                <div className="relative">
                  <select value={rearDevice} onChange={(e) => setRearDevice(e.target.value)} className="w-full bg-black/20 border border-white/10 rounded-xl p-3.5 text-sm appearance-none outline-none focus:border-[#00f0ff] focus:ring-1 focus:ring-[#00f0ff]/50 transition-all cursor-pointer hover:bg-black/30">
                    {outputs.map(o => <option key={`rear-${o.id}`} value={o.id} className="bg-slate-900">{o.name}</option>)}
                  </select>
                  <ChevronDown className="w-4 h-4 absolute right-4 top-4 text-slate-400 pointer-events-none" />
                </div>
              </div>
              <div>
                <label className="text-xs uppercase tracking-widest text-indigo-300 mb-2 block font-semibold">Stereo Upmix Mode</label>
                <div className="relative">
                  <select value={upmixMode} onChange={(e) => setUpmixMode(e.target.value)} className="w-full bg-black/20 border border-white/10 rounded-xl p-3.5 text-sm appearance-none outline-none focus:border-[#00f0ff] focus:ring-1 focus:ring-[#00f0ff]/50 transition-all cursor-pointer hover:bg-black/30">
                    <option value="mirror" className="bg-slate-900">Mirror Stereo (Duplicate FL/FR)</option>
                    <option value="matrix" className="bg-slate-900">Matrix Upmix (Ambient Out-of-Phase)</option>
                    <option value="mute" className="bg-slate-900">Mute Rear Speakers</option>
                  </select>
                  <ChevronDown className="w-4 h-4 absolute right-4 top-4 text-slate-400 pointer-events-none" />
                </div>
              </div>
            </div>
          </div>

          <div className="glass-panel rounded-2xl p-6 animate-fade-in-up delay-150">
             <h2 className="text-lg font-semibold text-white mb-2 flex items-center gap-2">
               <Sliders className="w-5 h-5 text-[#00f0ff]"/> Crossover & Bass Management
             </h2>
             <p className="text-sm text-slate-400 mb-6">Route low-frequency bass signals from satellites to the subwoofer channel.</p>
             
             <div className="flex items-center justify-between mb-6">
               <div className="flex flex-col">
                 <span className="font-medium text-slate-200">Active Crossover</span>
                 <span className="text-xs text-slate-400">Redirect satellite bass to subwoofer</span>
               </div>
               <button 
                 onClick={() => setCrossoverEnabled(!crossoverEnabled)}
                 className={`w-12 h-6 rounded-full transition-colors cursor-pointer relative ${crossoverEnabled ? 'bg-[#00f0ff]' : 'bg-slate-700'}`}
               >
                 <div className={`w-5 h-5 rounded-full bg-slate-900 absolute top-0.5 transition-all ${crossoverEnabled ? 'left-[26px]' : 'left-0.5'}`}></div>
               </button>
             </div>

              <div className={`transition-all duration-300 ${crossoverEnabled ? 'opacity-100' : 'opacity-40'}`}>
                <div className="mt-4 p-4 rounded-xl bg-black/30 border border-white/5 space-y-3">
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-400 font-medium">Channel Speakers High-Pass (HPF)</span>
                    <span className="text-[#00f0ff] font-bold">80 Hz (Starts from 80Hz)</span>
                  </div>
                  <div className="w-full bg-slate-800/80 h-1.5 rounded-full overflow-hidden">
                    <div className="bg-gradient-to-r from-indigo-500 to-[#00f0ff] h-full rounded-full transition-all duration-500" style={{ width: crossoverEnabled ? '40%' : '0%' }}></div>
                  </div>
                  <div className="flex justify-between text-xs pt-1">
                    <span className="text-slate-400 font-medium">Subwoofer Low-Pass (LPF)</span>
                    <span className="text-[#00f0ff] font-bold">120 Hz (Covers 0-120Hz)</span>
                  </div>
                  <div className="w-full bg-slate-800/80 h-1.5 rounded-full overflow-hidden">
                    <div className="bg-gradient-to-r from-indigo-500 to-[#00f0ff] h-full rounded-full transition-all duration-500" style={{ width: crossoverEnabled ? '60%' : '0%' }}></div>
                  </div>
                </div>
              </div>
          </div>

          <div className="glass-panel rounded-2xl p-6 flex-1 animate-fade-in-up delay-200">
             <h2 className="text-lg font-semibold text-white mb-2 flex items-center gap-2"><Clock className="w-5 h-5 text-[#00f0ff]"/> Sync & Latency</h2>
             <p className="text-sm text-slate-400 mb-6">Adjust millisecond delays to perfectly align USB-C output with AUX output.</p>
             
             <div className="space-y-8">
                <div>
                  <div className="flex justify-between text-sm mb-3">
                    <span className="font-medium text-slate-200">Front Delay</span>
                    <span className="text-[#00f0ff] font-bold">{frontDelay} ms</span>
                  </div>
                  <input type="range" min="0" max="100" value={frontDelay} className="w-full cursor-pointer" onChange={(e) => setFrontDelay(parseInt(e.target.value))} />
                </div>
                {activeTab === '3dev' && (
                  <div>
                    <div className="flex justify-between text-sm mb-3">
                      <span className="font-medium text-slate-200">Center Delay</span>
                      <span className="text-[#00f0ff] font-bold">{centerDelay} ms</span>
                    </div>
                    <input type="range" min="0" max="100" value={centerDelay} className="w-full cursor-pointer" onChange={(e) => setCenterDelay(parseInt(e.target.value))} />
                  </div>
                )}
                <div>
                  <div className="flex justify-between text-sm mb-3">
                    <span className="font-medium text-slate-200">Rear Delay (USB-C Compensation)</span>
                    <span className="text-[#00f0ff] font-bold">{rearDelay} ms</span>
                  </div>
                  <input type="range" min="0" max="100" value={rearDelay} className="w-full cursor-pointer" onChange={(e) => setRearDelay(parseInt(e.target.value))} />
                </div>
             </div>
             
             <button className="mt-8 w-full py-3 bg-black/20 hover:bg-white/10 border border-white/10 rounded-xl text-sm font-medium transition-all duration-300 flex items-center justify-center gap-2 cursor-pointer group">
                <Zap className="w-4 h-4 text-[#00f0ff] group-hover:scale-110 transition-transform" /> Auto-Calibrate Sync
             </button>
             
             <button 
                onClick={toggleSyncTest}
                className={`mt-4 w-full py-3 border text-sm font-medium transition-all duration-300 flex items-center justify-center gap-2 cursor-pointer group rounded-xl ${
                   syncTestPlaying 
                     ? 'bg-red-500/20 hover:bg-red-500/30 border-red-500/40 text-red-200 shadow-[0_0_15px_rgba(239,68,68,0.2)] animate-pulse'
                     : 'bg-indigo-500/10 hover:bg-indigo-500/20 border-indigo-500/30 text-indigo-200'
                }`}
             >
                <Activity className={`w-4 h-4 ${syncTestPlaying ? 'text-red-400' : 'text-indigo-400'}`} />
                {syncTestPlaying ? 'Stop Sync Test Noise' : 'Play Sync Test Noise'}
             </button>
          </div>
        </div>

        {/* Middle Column: Visualizer & Levels */}
        <div className="lg:col-span-2 flex flex-col gap-6">
          <div className="glass-panel rounded-2xl p-6 flex flex-col animate-fade-in-up delay-200">
            <h2 className="text-lg font-semibold text-white mb-6 flex items-center justify-between border-b border-white/10 pb-4">
              <div className="flex items-center gap-2">
                <Activity className="w-5 h-5 text-[#00f0ff]"/> Real-Time Routing
              </div>
              <div className="flex items-center gap-3">
                {routingActive && (
                   <span className="flex h-3 w-3 relative">
                     <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[#00f0ff] opacity-75"></span>
                     <span className="relative inline-flex rounded-full h-3 w-3 bg-[#00f0ff]"></span>
                   </span>
                )}
                <span className={`text-xs px-3 py-1.5 rounded-full font-medium ${audioFormat.includes('Waiting') ? 'bg-slate-800 text-slate-400 border border-white/5' : 'bg-[#00f0ff]/10 text-[#00f0ff] border border-[#00f0ff]/30 shadow-[0_0_10px_rgba(0,240,255,0.2)]'}`}>{audioFormat}</span>
              </div>
            </h2>
            {routingActive && numChannels < 6 && (
              <div className="mb-6 text-xs text-yellow-300 bg-yellow-400/10 p-3 rounded-xl border border-yellow-400/20 text-center shadow-inner">
                 Stream is limited to Stereo. Please configure your Virtual Audio Cable to <b>7.1 Surround</b> in Windows Sound Control Panel (mmsys.cpl).
              </div>
            )}
            
            <div className="w-full py-4 flex items-center justify-center">
              {/* Dynamic visualizer representing 5.1 layout */}
              <div className="w-full max-w-2xl">
                 {/* Front Row */}
                 <div className="flex justify-between items-center px-4 md:px-12 mb-8">
                    <SpeakerNode label="FL" active={routingActive} level={peaks[0]} />
                    <SpeakerNode label="C" active={routingActive && numChannels >= 6} level={peaks[2]} />
                    <SpeakerNode label="FR" active={routingActive} level={peaks[1]} />
                 </div>
                 
                 {/* Center/LFE Row */}
                 <div className="flex justify-center items-center mb-8 relative">
                    <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                       {routingActive && (
                          <div className="relative flex items-center justify-center">
                            <div className="absolute w-36 h-36 rounded-full border border-[#00f0ff]/20 animate-[ping_3s_cubic-bezier(0,0,0.2,1)_infinite]"></div>
                            <div className="absolute w-24 h-24 rounded-full border border-[#00f0ff]/40 animate-[ping_2s_cubic-bezier(0,0,0.2,1)_infinite]"></div>
                          </div>
                       )}
                    </div>
                    <SpeakerNode label="LFE" active={routingActive && numChannels >= 6} level={peaks[3]} isSub />
                 </div>

                 {/* Rear Row */}
                 <div className="flex justify-between items-center px-8 md:px-24">
                    <SpeakerNode label="RL" active={routingActive && (numChannels >= 6 || upmixMode !== 'mute')} level={peaks[4]} />
                    <SpeakerNode label="RR" active={routingActive && (numChannels >= 6 || upmixMode !== 'mute')} level={peaks[5]} />
                 </div>
              </div>
            </div>
          </div>

          <div className="glass-panel rounded-2xl p-6 flex-1 animate-fade-in-up delay-300">
             <div className="flex items-center justify-between mb-6 pb-4 border-b border-white/10">
               <h2 className="text-lg font-semibold text-white flex items-center gap-2"><Sliders className="w-5 h-5 text-[#00f0ff]"/> Channel Mixer</h2>
               <button className="text-xs text-[#00f0ff] hover:text-white flex items-center gap-1 transition-colors bg-[#00f0ff]/10 px-3 py-1.5 rounded-lg border border-[#00f0ff]/20"><Settings className="w-4 h-4"/> Advanced Matrix</button>
             </div>

             <div className="grid grid-cols-2 gap-8">
                {/* Front Mix */}
                 <div className="space-y-5">
                  <h3 className="text-xs font-bold text-indigo-300 uppercase tracking-widest border-b border-white/10 pb-2">Front Speakers Mix</h3>
                  <MixerChannel label="Front Left (FL)" value={volFL} setValue={setVolFL} />
                  <MixerChannel label="Front Right (FR)" value={volFR} setValue={setVolFR} />
                  <MixerChannel label="Center (C)" value={volC} setValue={setVolC} />
                  <MixerChannel label="Subwoofer (LFE)" value={volLFE} setValue={setVolLFE} />
                  <div className="grid grid-cols-4 gap-2 pt-4">
                    <TestButton onClick={() => testSpeaker('FL', true)} label="FL" />
                    <TestButton onClick={() => testSpeaker('FR', true)} label="FR" />
                    <TestButton onClick={() => testSpeaker('C', true)} label="C" />
                    <TestButton onClick={() => testSpeaker('LFE', true)} label="Sub" />
                  </div>
                </div>

                {/* Rear Mix */}
                <div className="space-y-5">
                  <h3 className="text-xs font-bold text-indigo-300 uppercase tracking-widest border-b border-white/10 pb-2">Rear Speakers Mix</h3>
                  <MixerChannel label="Rear Left (RL)" value={volRL} setValue={setVolRL} />
                  <MixerChannel label="Rear Right (RR)" value={volRR} setValue={setVolRR} />
                  <div className="flex gap-2 pt-4">
                    <TestButton onClick={() => testSpeaker('RL', false)} label="Test RL" />
                    <TestButton onClick={() => testSpeaker('RR', false)} label="Test RR" />
                  </div>
                </div>
             </div>
          </div>
        </div>

      </main>
      )}
    </div>
  );
}

function TestButton({ onClick, label }: { onClick: () => void, label: string }) {
  return (
    <button onClick={onClick} className="w-full py-2 bg-black/30 border border-white/10 rounded-lg hover:border-[#00f0ff]/50 hover:bg-[#00f0ff]/10 text-xs font-semibold text-slate-300 hover:text-white transition-all cursor-pointer shadow-sm">
      {label}
    </button>
  );
}

function SpeakerNode({ label, active, level = 0, isSub = false }: { label: string, active: boolean, level?: number, isSub?: boolean }) {
  const showBars = active && level > 0.001;
  const rms = Math.sqrt(level);
  return (
    <div className={`flex flex-col items-center gap-3 transition-all duration-300 ${active ? 'opacity-100' : 'opacity-40'}`}>
      <div className="relative">
         <div 
           className={`flex items-center justify-center rounded-2xl shadow-xl ${isSub ? 'w-16 h-16' : 'w-14 h-20'} ${active ? 'bg-gradient-to-b from-slate-800 to-slate-900 border-2 border-[#00f0ff]' : 'bg-slate-900 border border-white/10'}`}
           style={{
             transform: active ? `scale(${1 + rms * 0.12})` : 'scale(1)',
             boxShadow: active ? `0 0 ${10 + rms * 30}px rgba(0, 240, 255, ${0.3 + rms * 0.7})` : 'none',
             transition: 'transform 0.05s ease-out, box-shadow 0.05s ease-out',
           }}
         >
           {isSub ? <Layers className={`w-8 h-8 ${active ? 'text-[#00f0ff]' : 'text-slate-600'}`} /> : <Speaker className={`w-7 h-7 ${active ? 'text-[#00f0ff]' : 'text-slate-600'}`} />}
         </div>
         
         {/* Live Audio Bars for active speakers */}
         {showBars && (
            <div className="absolute -right-4 top-1/2 -translate-y-1/2 flex items-end gap-0.5 h-6">
              <div className="w-1 bg-[#00f0ff] rounded-t transition-all duration-75" style={{ height: `${Math.min(100, Math.max(15, rms * 100))}%` }}></div>
              <div className="w-1 bg-[#00f0ff] rounded-t transition-all duration-75" style={{ height: `${Math.min(100, Math.max(15, rms * 80))}%` }}></div>
              <div className="w-1 bg-[#00f0ff] rounded-t transition-all duration-75" style={{ height: `${Math.min(100, Math.max(15, rms * 60))}%` }}></div>
            </div>
         )}
      </div>
      <span className={`text-sm font-bold tracking-wider ${active ? 'text-white drop-shadow-[0_0_5px_rgba(255,255,255,0.5)]' : 'text-slate-500'}`}>{label}</span>
    </div>
  )
}

function MixerChannel({ label, value, setValue }: { label: string, value: number, setValue: (v: number) => void }) {
  return (
    <div className="group">
      <div className="flex justify-between text-xs mb-3">
        <span className="text-slate-400 group-hover:text-slate-200 transition-colors">{label}</span>
        <span className="text-white font-medium">{value}%</span>
      </div>
      <input type="range" min="0" max="100" value={value} className="w-full cursor-pointer" onChange={(e) => setValue(parseInt(e.target.value))} />
    </div>
  )
}

export default App;
