import { request } from './client.js'

const path = groupId => `/groups/${groupId}/family`

export const familyApi = {
  get: groupId => request(path(groupId)),
  groups: () => request('/families'),
  createInvite: groupId => request(path(groupId) + '/invitations', { method: 'POST' }),
  revokeInvite: (groupId, id) => request(path(groupId) + '/invitations/' + id, { method: 'DELETE' }),
  preview: code => request('/families/preview', { method: 'POST', body: { code } }),
  join: (code, groupId) => request('/families/join', {
    method: 'POST', body: { code, group_id: groupId },
  }),
  preferences: (groupId, body) => request(path(groupId) + '/preferences', { method: 'PUT', body }),
  assign: (groupId, purchaseId, assigneeId) => request(path(groupId) + '/assignee', {
    method: 'PUT', body: { purchase_id: purchaseId, assignee_id: assigneeId },
  }),
}
