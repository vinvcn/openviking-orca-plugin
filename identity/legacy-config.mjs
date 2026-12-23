// Only shipped with legacy-read-only releases.
export {trialMessage} from './remember.mjs';
export function readOnlyConfig(config) {
  return {...config, enabled:true, peerId:'', explicitPeerId:'',
    effectivePeer:{peerId:'',legacyPeerId:''}, legacyPeerId:'',
    autoCapture:false, autoRecall:false, mcpEnabled:true, autoCommitOnCompact:false,
    sessionHistoryPointer:false, sealSecrets:false, takeoverEnabled:false,
    recallRewrite:'off', debug:false};
}
