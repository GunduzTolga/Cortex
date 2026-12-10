import { Capacitor } from '@capacitor/core';
import { LocalNotifications } from '@capacitor/local-notifications';
import { type Task } from './tasks';
import { FIRST_ID, LIMIT, reminders } from './reminders';

/** The reminders of reminders.ts set on the phone: ours cancelled, the new ones set; how many were set. */
export async function scheduleReminders(tasks: Task[]): Promise<number> {
  if (!Capacitor.isNativePlatform()) return 0;
  const pending = await LocalNotifications.getPending();
  const ours = pending.notifications.filter((one) => one.id >= FIRST_ID && one.id < FIRST_ID + LIMIT);
  if (ours.length) await LocalNotifications.cancel({ notifications: ours.map((one) => ({ id: one.id })) });
  const list = reminders(tasks, new Date());
  if (!list.length) return 0;
  const permission = await LocalNotifications.checkPermissions();
  if (permission.display !== 'granted' && (await LocalNotifications.requestPermissions()).display !== 'granted') return 0;
  await LocalNotifications.schedule({
    // Inexact: a morning reminder needs no exact alarm, and asking for one opens Android's alarm settings.
    notifications: list.map((one) => ({ id: one.id, title: one.title, body: one.body, schedule: { at: one.at, allowWhileIdle: true }, isExactNotification: false })),
  });
  return list.length;
}
