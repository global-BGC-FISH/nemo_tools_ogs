import numpy as np
import xarray as xr
import matplotlib.pyplot as plt
import cartopy.crs as ccrs
import cartopy.feature as cfeature
import xarray as xr
import matplotlib as mpl
from mpl_toolkits.axes_grid1.inset_locator import inset_axes

NFRAMES=12
NFRAMESp1=NFRAMES+1

#model output
output = '../MITgcm_2.8deg/CHL_1_year_BFM_V2.nc'
#output = 'CHL_1_year_BFM.nc'
ds_model = xr.open_dataset(output, decode_times=False)
#take surface layer as the first layer along the dimension "zc"
ds_model = ds_model.isel(z=0)
model_time =  np.arange(0, NFRAMES, 1,dtype=int)

# biomes dataset for model
biomes_model = 'Time_Varying_Biomes.MITgcm_2.8.nc'
ds_biomes_model = xr.open_dataset(biomes_model)
ds_biomes_model = ds_biomes_model.isel(year=0)
mean_biomes_model = ds_biomes_model.MeanBiomes.values


#increase the dimension of mean biomes from (lat,lon) to (time,lat,lon) to match the dimension of ds_cmems.CHL
model_time_mean_biomes = np.tile(mean_biomes_model, (len(ds_model.time), 1, 1))

bfm_mean = np.zeros((NFRAMES,17))

#mean_biomes is a gobal map with values from 1 to 17, each value idetifies a region
#do the mean of ds_cmems in each region and plot it
for i in range(1, 18):
    print('doing region', i)
    #get the mean of ds_cmems in each region
    mean_model = ds_model.Chl.where(model_time_mean_biomes == float(i)).mean(dim=['y', 'x'], skipna=True)
    bfm_mean[:,i-1] = mean_model.values[1:NFRAMESp1]
import pandas as pd
#save to csv bfm_mean
dic = {
    '1': bfm_mean[:,0],
    '2': bfm_mean[:,1],
    '3': bfm_mean[:,2],
    '4': bfm_mean[:,3],
    '5': bfm_mean[:,4],
    '6': bfm_mean[:,5],
    '7': bfm_mean[:,6],
    '8': bfm_mean[:,7],
    '9': bfm_mean[:,8],
    '10': bfm_mean[:,9],
    '11': bfm_mean[:,10],
    '12': bfm_mean[:,11],
    '13': bfm_mean[:,12],
    '14': bfm_mean[:,13],
    '15': bfm_mean[:,14],
    '16': bfm_mean[:,15],
    '17': bfm_mean[:,16]
}
df = pd.DataFrame(dic)
df.to_csv('bfm_mean.csv', index=False)