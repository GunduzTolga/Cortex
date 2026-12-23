import { useEffect, useMemo, useState } from 'react';
import { isOutTool, MEETING_TOOLS, type MeetingTool } from '@shared/meeting';
import { useChat } from '../chat/chatStore';
import { useTalkTools } from '../office/talkPrefs';

/** The tools the person has added that can write a note now: a model server that is up, a tool signed in to. */
export function useReadyTools(): MeetingTool[] {
  const auth = useChat((state) => state.auth);
  const office = useTalkTools();
  return useMemo(
    () =>
      MEETING_TOOLS.filter((id) => {
        const one = (auth ?? []).find((tool) => tool.id === id);
        if (isOutTool(id)) return Boolean(one?.installed && one.signedIn === true && one.chosen !== false);
        return office.some((tool) => tool.id === id && tool.state === 'ready') && one?.chosen !== false;
      }),
    [auth, office],
  );
}

/** The models a tool offers; null while asked. */
export function useToolModels(tool: MeetingTool | null): { models: string[]; loaded: string[] } | null {
  const [models, setModels] = useState<{ models: string[]; loaded: string[] } | null>(null);
  useEffect(() => {
    setModels(null);
    if (!tool) return;
    let live = true;
    window.cortex.meeting.models(tool).then(
      (found) => live && setModels(found),
      () => live && setModels({ models: [], loaded: [] }),
    );
    return () => {
      live = false;
    };
  }, [tool]);
  return models;
}
