'use strict';

// Render text only. Image fetches, raw HTML and third-party embeds are disabled.
const prose = window.markdownit({html:false,linkify:false,typographer:false})
  .disable(['image','autolink']);
prose.validateLink = href => /^https:\/\/[^\s]+$/i.test(href);
function typeset(source,displayMode) {
  try {
    return window.katex.renderToString(source,{
      displayMode,output:'mathml',throwOnError:true,trust:false,maxExpand:500,maxSize:20
    });
  } catch {
    return '<code class="math-error">'+prose.utils.escapeHtml(source)+'</code>';
  }
}

prose.inline.ruler.before('escape','math',(state,silent)=>{
  const start = state.pos;
  const marker = ['$$','\\[','\\(','$'].find(m=>state.src.startsWith(m,start));
  if (!marker) return false;
  const close = marker === '\\[' ? '\\]' : marker === '\\(' ? '\\)' : marker;
  const begin = start+marker.length;
  let end = state.src.indexOf(close,begin);
  while (end !== -1 && state.src[end-1] === '\\') end = state.src.indexOf(close,end+1);
  if (end <= begin || end+marker.length > state.posMax) return false;
  if (!silent) {
    const token = state.push('math','math',0);
    token.content = state.src.slice(begin,end);
    token.block = marker === '$$' || marker === '\\[';
  }
  state.pos = end+marker.length;
  return true;
});
prose.renderer.rules.math = (tokens,i)=>typeset(tokens[i].content,tokens[i].block);

function markdown(text) {
  return '<div class="prose">'+prose.render(text)+'</div>';
}
