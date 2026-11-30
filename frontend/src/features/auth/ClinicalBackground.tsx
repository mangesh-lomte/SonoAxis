import React, { useEffect, useRef, useState } from 'react';

const VERTEX_SHADER_SOURCE = `attribute vec2 a_position;
varying vec2 v_texCoord;
void main() {
  v_texCoord = a_position * 0.5 + 0.5;
  gl_Position = vec4(a_position, 0.0, 1.0);
}`;

const FRAGMENT_SHADER_SOURCE = `precision highp float;
uniform float u_time;
uniform vec2 u_resolution;

// Simplex-inspired smooth noise for organic acoustic ultrasound wave propagation
vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec2 mod289(vec2 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
vec3 permute(vec3 x) { return mod289(((x*34.0)+1.0)*x); }

float snoise(vec2 v) {
    const vec4 C = vec4(0.211324865405187,
                        0.366025403784439,
                        -0.577350269189626,
                        0.024390243902439);
    vec2 i  = floor(v + dot(v, C.yy) );
    vec2 x0 = v -   i + dot(i, C.xx);
    vec2 i1;
    i1 = (x0.x > x0.y) ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
    vec4 x12 = x0.xyxy + C.xxzz;
    x12.xy -= i1;
    i = mod289(i);
    vec3 p = permute( permute( i.y + vec3(0.0, i1.y, 1.0 ))
        + i.x + vec3(0.0, i1.x, 1.0 ));
    vec3 m = max(0.5 - vec3(dot(x0,x0), dot(x12.xy,x12.xy), dot(x12.zw,x12.zw)), 0.0);
    m = m*m ;
    m = m*m ;
    vec3 x = 2.0 * fract(p * C.www) - 1.0;
    vec3 h = abs(x) - 0.5;
    vec3 ox = floor(x + 0.5);
    vec3 a0 = x - ox;
    m *= 1.79284291400159 - 0.85373472095314 * ( a0*a0 + h*h );
    vec3 g;
    g.x  = a0.x  * x0.x  + h.x  * x0.y;
    g.yz = a0.yz * x12.xz + h.yz * x12.yw;
    return 130.0 * dot(m, g);
}

void main() {
    vec2 uv = gl_FragCoord.xy / u_resolution.xy;
    vec2 p = (gl_FragCoord.xy - 0.5 * u_resolution.xy) / min(u_resolution.y, u_resolution.x);

    // Deep obsidian clinical background (#050b18 to #081426)
    vec3 baseColor = mix(vec3(0.02, 0.04, 0.09), vec3(0.04, 0.08, 0.16), uv.y);

    // Ambient soundwave radial propagation
    float dist = length(p);
    float t = u_time * 0.45;

    // Multi-harmonic acoustic ultrasound sweep
    float wave1 = sin(dist * 18.0 - t * 2.5 + snoise(p * 2.0 + t * 0.2) * 2.2);
    float wave2 = cos(p.x * 12.0 + p.y * 6.0 - t * 1.8 + snoise(p * 3.5 - t * 0.15) * 1.8);
    float wave3 = sin(length(p - vec2(0.3, -0.2)) * 14.0 - t * 2.0);

    // Harmonic resonant Doppler flow lines
    float acousticRays = pow(abs(wave1 * 0.5 + wave2 * 0.3 + wave3 * 0.2), 3.0);

    // Sonographic teal and cyan diagnostic color mapping
    vec3 cyanGlow = vec3(0.04, 0.72, 0.82); // #06b6d4
    vec3 tealGlow = vec3(0.05, 0.58, 0.53); // #0d9488
    vec3 deepNavy = vec3(0.03, 0.12, 0.28);

    // Fine interference sonar grid lines
    float grid = step(0.97, fract(p.x * 24.0)) * 0.04 + step(0.97, fract(p.y * 24.0)) * 0.04;

    // Vignette and center spotlight for the login modal
    float vignette = smoothstep(1.2, 0.2, dist);

    // Soft acoustic wave ribbons
    float ribbon = smoothstep(0.03, 0.0, abs(p.y - sin(p.x * 4.0 + t) * 0.15 - snoise(vec2(p.x * 1.5, t * 0.3)) * 0.1));
    float ribbon2 = smoothstep(0.025, 0.0, abs(p.y * 1.2 + cos(p.x * 3.5 - t * 0.8) * 0.18));

    vec3 waveColor = mix(tealGlow, cyanGlow, 0.5 + 0.5 * sin(p.x * 2.0 + t));

    vec3 finalColor = baseColor;
    finalColor += deepNavy * (1.0 - dist * 0.8);
    finalColor += waveColor * (acousticRays * 0.28 * vignette);
    finalColor += cyanGlow * (ribbon * 0.65 + ribbon2 * 0.45);
    finalColor += vec3(grid * 0.2);

    // Subtle pulsating center transducer emission
    float pulse = 0.5 + 0.5 * sin(t * 3.0);
    float centerAura = exp(-dist * 2.8) * (0.15 + 0.08 * pulse);
    finalColor += cyanGlow * centerAura;

    gl_FragColor = vec4(finalColor, 1.0);
}`;

const MAX_PIXEL_RATIO = 1.5;

const FALLBACK_GRADIENT_STYLE: React.CSSProperties = {
  background:
    'radial-gradient(circle at 50% 45%, rgba(6, 182, 212, 0.18) 0%, rgba(13, 148, 136, 0.1) 36%, rgba(8, 20, 38, 0.96) 72%, #050b18 100%), linear-gradient(180deg, #050b18 0%, #081426 100%)',
};

function compileShader(
  gl: WebGLRenderingContext,
  type: number,
  source: string,
): WebGLShader | null {
  const shader = gl.createShader(type);
  if (!shader) return null;
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    if (import.meta.env.DEV) {
      console.error('ClinicalBackground shader compilation failed:', gl.getShaderInfoLog(shader));
    }
    gl.deleteShader(shader);
    return null;
  }
  return shader;
}

export const ClinicalBackground: React.FC = () => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [webglUnavailable, setWebglUnavailable] = useState(false);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const gl = canvas.getContext('webgl', {
      alpha: false,
      antialias: false,
      depth: false,
      stencil: false,
      powerPreference: 'low-power',
    }) || (canvas.getContext('experimental-webgl') as WebGLRenderingContext | null);

    if (!gl) {
      setWebglUnavailable(true);
      return;
    }

    const vertexShader = compileShader(gl, gl.VERTEX_SHADER, VERTEX_SHADER_SOURCE);
    const fragmentShader = compileShader(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER_SOURCE);
    if (!vertexShader || !fragmentShader) {
      if (vertexShader) gl.deleteShader(vertexShader);
      if (fragmentShader) gl.deleteShader(fragmentShader);
      setWebglUnavailable(true);
      return;
    }

    const program = gl.createProgram();
    if (!program) {
      gl.deleteShader(vertexShader);
      gl.deleteShader(fragmentShader);
      setWebglUnavailable(true);
      return;
    }

    gl.attachShader(program, vertexShader);
    gl.attachShader(program, fragmentShader);
    gl.linkProgram(program);

    if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
      if (import.meta.env.DEV) {
        console.error('ClinicalBackground shader link failed:', gl.getProgramInfoLog(program));
      }
      gl.deleteProgram(program);
      gl.deleteShader(vertexShader);
      gl.deleteShader(fragmentShader);
      setWebglUnavailable(true);
      return;
    }

    const quadBuffer = gl.createBuffer();
    if (!quadBuffer) {
      gl.deleteProgram(program);
      gl.deleteShader(vertexShader);
      gl.deleteShader(fragmentShader);
      setWebglUnavailable(true);
      return;
    }

    gl.useProgram(program);
    gl.bindBuffer(gl.ARRAY_BUFFER, quadBuffer);
    gl.bufferData(
      gl.ARRAY_BUFFER,
      new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
      gl.STATIC_DRAW,
    );

    const positionLocation = gl.getAttribLocation(program, 'a_position');
    if (positionLocation === -1) {
      gl.deleteBuffer(quadBuffer);
      gl.deleteProgram(program);
      gl.deleteShader(vertexShader);
      gl.deleteShader(fragmentShader);
      setWebglUnavailable(true);
      return;
    }

    gl.enableVertexAttribArray(positionLocation);
    gl.vertexAttribPointer(positionLocation, 2, gl.FLOAT, false, 0, 0);

    const uTimeLocation = gl.getUniformLocation(program, 'u_time');
    const uResolutionLocation = gl.getUniformLocation(program, 'u_resolution');

    const syncSize = () => {
      const cssWidth = canvas.clientWidth || window.innerWidth || 1280;
      const cssHeight = canvas.clientHeight || window.innerHeight || 720;
      const dprCap = cssWidth < 640 ? 1.25 : MAX_PIXEL_RATIO;
      const dpr = Math.min(window.devicePixelRatio || 1, dprCap);
      const targetWidth = Math.max(1, Math.floor(cssWidth * dpr));
      const targetHeight = Math.max(1, Math.floor(cssHeight * dpr));

      if (canvas.width !== targetWidth || canvas.height !== targetHeight) {
        canvas.width = targetWidth;
        canvas.height = targetHeight;
      }
    };

    const drawFrame = (elapsedSeconds: number) => {
      if (gl.isContextLost()) return;
      gl.viewport(0, 0, canvas.width, canvas.height);
      if (uTimeLocation) gl.uniform1f(uTimeLocation, elapsedSeconds);
      if (uResolutionLocation) gl.uniform2f(uResolutionLocation, canvas.width, canvas.height);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };

    const motionQuery =
      typeof window.matchMedia === 'function'
        ? window.matchMedia('(prefers-reduced-motion: reduce)')
        : null;

    let rafId = 0;
    let disposed = false;
    let lastTimestampMs: number | null = null;
    let elapsedShaderSeconds = 0;
    let timeScale = motionQuery?.matches ? 0.16 : 1.0;

    const renderLoop = (timestampMs: number) => {
      if (disposed) return;
      if (lastTimestampMs !== null) {
        // Clamp delta so returning from a background tab stays smooth without jumps
        const deltaSeconds = Math.min(Math.max(timestampMs - lastTimestampMs, 0) * 0.001, 0.1);
        elapsedShaderSeconds += deltaSeconds * timeScale;
      }
      lastTimestampMs = timestampMs;
      drawFrame(elapsedShaderSeconds);
      rafId = window.requestAnimationFrame(renderLoop);
    };

    const handleResize = () => {
      syncSize();
      if (!disposed) {
        drawFrame(elapsedShaderSeconds);
      }
    };

    let resizeObserver: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(handleResize);
      resizeObserver.observe(canvas);
    } else {
      window.addEventListener('resize', handleResize);
    }

    const handleMotionChange = () => {
      if (!disposed && motionQuery) {
        timeScale = motionQuery.matches ? 0.16 : 1.0;
      }
    };
    motionQuery?.addEventListener?.('change', handleMotionChange);

    syncSize();
    drawFrame(elapsedShaderSeconds);
    rafId = window.requestAnimationFrame(renderLoop);

    return () => {
      disposed = true;
      if (rafId) {
        window.cancelAnimationFrame(rafId);
      }
      resizeObserver?.disconnect();
      window.removeEventListener('resize', handleResize);
      motionQuery?.removeEventListener?.('change', handleMotionChange);

      if (!gl.isContextLost()) {
        gl.bindBuffer(gl.ARRAY_BUFFER, null);
        gl.deleteBuffer(quadBuffer);
        gl.useProgram(null);
        gl.deleteProgram(program);
        gl.deleteShader(vertexShader);
        gl.deleteShader(fragmentShader);
      }
    };
  }, []);

  return (
    <div
      className="fixed inset-0 w-full h-dvh pointer-events-none z-0 overflow-hidden"
      style={FALLBACK_GRADIENT_STYLE}
      aria-hidden="true"
    >
      {!webglUnavailable && (
        <canvas
          ref={canvasRef}
          className="block w-full h-full pointer-events-none"
          data-testid="clinical-shader-canvas"
        />
      )}
      <div
        className="absolute inset-0 pointer-events-none"
        style={{
          background:
            'radial-gradient(circle at center, rgba(2, 6, 23, 0.14) 0%, rgba(2, 6, 23, 0.42) 100%)',
        }}
      />
    </div>
  );
};

export const ClinicalShaderBackground = ClinicalBackground;
