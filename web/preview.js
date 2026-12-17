'use strict';

// Static builds have no checkout service. Only the open lighthouse fixtures
// may ever enter the simulator. No credentials, payment tokens or identity.
window.academyPreview = async (action, data, course) => {
  if (course.id !== 'zero' || course.access !== 'demo') throw Error('Unsupported static operation');
  const status = academyStorage.getItem('demo-order') || 'new';
  if (action === 'status') return {status,simulator:true};
  if (action === 'order') academyStorage.setItem('demo-order','pending');
  else if (action === 'simulate' && status === 'pending') {
    academyStorage.setItem('demo-order',data.success?'paid':'failed');
  } else if (action === 'exam' && status === 'paid' && data.step === 'watch') {
    const {threshold,examples,choices} = await (await get('/practice/check.json')).json();
    const review = [];
    for (const [id,[expected,topic]] of Object.entries(examples)) {
      const actual = String(data.answers[id] ?? '').trim().replace(',','.');
      const correct = choices.includes(id) ? actual === expected :
        /^-?[0-9]{1,12}([.][0-9]{1,8})?$/.test(actual) && Number(actual) === Number(expected);
      if (!correct) review.push(topic);
    }
    const total = Object.keys(examples).length;
    const score = total-review.length;
    return {score,total,threshold,passed:score>=threshold,review};
  } else throw Error('Unsupported demo operation');
  return {};
};
