# 🎧 EasySurround

> Professional real-time multi-channel audio routing and surround sound synchronization engine for Windows.

EasySurround is a high-performance audio engine built on top of native Windows WASAPI loopback session capture and processing kernels. It allows users to decode multi-channel audio tracks (5.1/7.1) from movies, games, or media players in real-time, and route them to multiple separate physical audio adapters (e.g. onboard ports, USB sound cards, Bluetooth lines, AUX connections) in perfect synchronization.

---

## ⚡ Core Features

- **Multi-Device Splitting**: Route channels (FL/FR, Center/Subwoofer, RL/RR) to completely different physical hardware cards.
- **Sub-Millisecond WASAPI Engine**: Low-latency loopback streaming with negligible audio buffer delays.
- **Linkwitz-Riley Active Crossover**: Redirect low-frequency bass (LPF) to the subwoofer channel while keeping high signals on satellites (HPF).
- **Latency Delay Lines**: Adjust delay offsets (up to 100ms) on each speaker channel to compensate for slower USB or Bluetooth adapters.
- **Hardware Volume Sync**: Automatically mirror relative gain levels to each connected audio session when Windows volume keystrokes are registered.
- **Surround Mixer & Matrix Upmix**: Support for matrix surround upmixing for stereo streams, duplicate front outputs, and speaker position test sweeps.
- **Real-Time Visualizer**: Interactive decibel peak levels monitor tracking the status of all active surround sound channels.

---

## 🛠️ Installation & Setup

1. **Install Virtual Cable**: Install a virtual audio device, such as [VB-Cable](https://vb-audio.com/Cable/), and set it as your default playback device in Windows. Configure it as a **5.1 or 7.1 Speaker** in the Windows Sound Control Panel (`mmsys.cpl`).
2. **Assign Endpoints**: Launch EasySurround and assign physical audio devices to their corresponding output roles (Front Output, Rear Output, Center/Subwoofer).
3. **Play Surround Audio**: Play any movie, game, or audio format containing 5.1/7.1 streams. EasySurround will decode, balance, and route signals to your hardware endpoints simultaneously.

---

## 💻 Tech Stack

- **Backend**: Python 3, PyAudio / PortAudio, WASAPI bindings, custom Linkwitz-Riley DSP algorithms, WebSocket API server.
- **Frontend**: Electron shell, Vite, React (TypeScript), Tailwind CSS, Lucide icons.

---

## 👨‍💻 Developer & Profiles

Developed with passion by **Abhinav**.

- **GitHub**: [@abhinav2231](https://github.com/abhinav2231)
- **Instagram**: [@ig_abhi.nav](https://instagram.com/ig_abhi.nav)
- **LinkedIn**: [abhinav_2231](https://linkedin.com/in/abhinav_2231)

---

## 📄 License

Open source under the [MIT License](LICENSE.txt).
