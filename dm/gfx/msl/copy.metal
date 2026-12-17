// Texture copies drawn as a render pass: colour, depth and stencil (nvn_mtl.m copy_t2t_draw)
#include <metal_stdlib>
using namespace metal;
struct V { float4 p [[position]]; };
vertex V vs(uint id [[vertex_id]]) { float2 uv = float2((id << 1) & 2, id & 2); V o; o.p = float4(uv * float2(2, -2) + float2(-1, 1), 0, 1); return o; }
// p[0] = source origin (texels) + source texels per destination texel, p[1] = destination origin + source level size
fragment float4 fs(V in [[stage_in]], texture2d<float> t [[texture(0)]], sampler s [[sampler(0)]], constant float4 *p [[buffer(0)]]) {
  float2 st = p[0].xy + (in.p.xy - p[1].xy) * p[0].zw; return t.sample(s, st / p[1].zw, level(0)); }
// DLSS's alpha-only pass: p[2] bounds the input content's texel centers. Clamp before sampling so padding around a dynamic or offset input never contributes alpha.
fragment float4 fsa(V in [[stage_in]], texture2d<float> t [[texture(0)]], sampler s [[sampler(0)]], constant float4 *p [[buffer(0)]]) {
  float2 st = p[0].xy + (in.p.xy - p[1].xy) * p[0].zw; st = clamp(st, p[2].xy, p[2].zw); return float4(0, 0, 0, t.sample(s, st / p[1].zw, level(0)).a); }
// fs with each colour channel squared, keeping its sign: c * |c| (COPY_T2T_SQUARE: an upscaler's square-rooted input into linear colour, up_mfx_encode)
fragment float4 fsq(V in [[stage_in]], texture2d<float> t [[texture(0)]], sampler s [[sampler(0)]], constant float4 *p [[buffer(0)]]) {
  float2 st = p[0].xy + (in.p.xy - p[1].xy) * p[0].zw; float4 c = t.sample(s, st / p[1].zw, level(0)); return float4(c.rgb * abs(c.rgb), c.a); }
// The copies around MetalFX's spatial scaler (up_mfx_encode). p[2].x = blend with t1, a smooth picture of the same rectangle (0 = none); p[2].y = 1: the colour squared, sign kept
// (square-root-encoded colour into linear); p[2].zw = t1's coordinate per source texel of the rectangle
fragment float4 fsup(V in [[stage_in]], texture2d<float> t [[texture(0)]], texture2d<float> t1 [[texture(1)]], texture2d<float> history [[texture(2)]], sampler s [[sampler(0)]], constant float4 *p [[buffer(0)]]) {
  float2 st = p[0].xy + (in.p.xy - p[1].xy) * p[0].zw; float4 c = t.sample(s, st / p[1].zw, level(0));
  if (p[2].x > 0) c = mix(c, t1.sample(s, (st - p[0].xy) * p[2].zw, level(0)), p[2].x);
  // Negative mode: reduce stair steps along the local edge tangent. Work
  // in linear RGB but estimate contrast in a perceptual space for HDR.
  if (p[2].y < 0) {
    float2 px = 1.0f / p[1].zw, uv = st * px;
    float3 w = float3(0.2126f, 0.7152f, 0.0722f);
    float3 n = t.sample(s,uv-float2(0,px.y),level(0)).rgb;
    float3 b = t.sample(s,uv+float2(0,px.y),level(0)).rgb;
    float3 l = t.sample(s,uv-float2(px.x,0),level(0)).rgb;
    float3 r = t.sample(s,uv+float2(px.x,0),level(0)).rgb;
    float4 y = sqrt(max(float4(dot(n,w),dot(b,w),dot(l,w),dot(r,w)),0.0f));
    float center = sqrt(max(dot(c.rgb,w),0.0f));
    float hi = max(center,max(max(y.x,y.y),max(y.z,y.w)));
    float lo = min(center,min(min(y.x,y.y),min(y.z,y.w)));
    float span = hi-lo, threshold = max(0.025f,hi*0.085f);
    if (span > threshold) {
      float2 tangent = float2(y.y-y.x,y.z-y.w);
      float len = max(abs(tangent.x),abs(tangent.y));
      float2 d = px*tangent/max(len,0.0001f);
      float3 along = 0.5f*(t.sample(s,uv+0.85f*d,level(0)).rgb+t.sample(s,uv-0.85f*d,level(0)).rgb);
      float3 avg = (n+b+l+r)*0.25f;
      float detail = saturate(abs(center-dot(y,float4(0.25f))) / span);
      float3 filtered = mix(c.rgb,along,0.55f*saturate(len/span));
      // Isolated highlights and near-Nyquist patterns need stronger
      // suppression than coherent lines. Keep the operation in linear RGB.
      float isolated = smoothstep(0.48f,0.95f,detail);
      filtered = mix(filtered,avg,0.26f*detail*detail + 0.16f*isolated);
      float2 sceneUV = (st - p[0].xy) * p[2].zw;
      float3 raw = t1.sample(s,sceneUV,level(0)).rgb;
      float3 low = min(min(n,b),min(l,r)), high = max(max(n,b),max(l,r));
      filtered = mix(filtered,clamp(raw,min(low,c.rgb),max(high,c.rgb)),0.16f*isolated);
      if (p[2].y < -1.5f) {
        // Nonrecursive, same-position history. Bound by both the current
        // neighborhood and a small local change limit. Reject moving edges,
        // disocclusions and chroma changes even at equal luminance.
        float3 old = history.sample(s,sceneUV,level(0)).rgb;
        float3 delta = abs(sqrt(max(old,0.0f))-sqrt(max(raw,0.0f)));
        float diff = max(delta.r,max(delta.g,delta.b)) / max(hi,0.1f);
        float trust = 1.0f-smoothstep(0.04f,0.20f,diff);
        float3 limit = max(abs(raw),float3(hi*hi*0.20f))*0.12f;
        float3 stable = clamp(old,raw-limit,raw+limit);
        filtered += (stable-raw)*(0.35f*trust);
        filtered = clamp(filtered,min(low,c.rgb),max(high,c.rgb));
      }
      c.rgb = mix(c.rgb,filtered,smoothstep(threshold,2.5f*threshold,span));
    }
  }
  if (p[2].y > 0) c.rgb = c.rgb * abs(c.rgb);
  return c; }
struct D { float d [[depth(any)]]; };
fragment D fsd(V in [[stage_in]], depth2d<float> t [[texture(0)]], sampler s [[sampler(0)]], constant float4 *p [[buffer(0)]]) {
  float2 st = p[0].xy + (in.p.xy - p[1].xy) * p[0].zw; D o; o.d = t.read(uint2(st)); return o; }
struct DS { float d [[depth(any)]]; uint s [[stencil]]; };
fragment DS fsds(V in [[stage_in]], depth2d<float> t [[texture(0)]], texture2d<uint> ts [[texture(1)]], constant float4 *p [[buffer(0)]]) {
  float2 st = p[0].xy + (in.p.xy - p[1].xy) * p[0].zw; DS o; o.d = t.read(uint2(st)); o.s = ts.read(uint2(st)).r; return o; }
